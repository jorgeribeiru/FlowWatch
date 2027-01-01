"""Kits artificiais mínimos exercitam falhas sem tocar no material externo."""

import hashlib
from pathlib import Path

import duckdb
import pytest

from flowwatch.ingest import load, sources

MANIFEST = "fontes/manifesto_originais.csv"
FUNNEL = "2026-10_funil-de-conversao.csv"
CALLS = "2026-10_chamadas-entre-instituicoes_recorte_btg_nu.csv"


def checksums(root):
    files = [root / MANIFEST, *sorted((root / "entrada").glob("*.csv"))]
    (root / "SHA256SUMS.txt").write_text(
        "".join(
            f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(root).as_posix()}\n"
            for p in files
        ),
        encoding="utf-8",
    )


def make_kit(root: Path) -> Path:
    data = root / "entrada"
    data.mkdir()
    (root / "fontes").mkdir()
    manifest = ["arquivo;versao;linhas"]
    for month in ("2026-10", "2026-11"):
        funnel = f"{month}_funil-de-conversao"
        calls = f"{month}_chamadas-entre-instituicoes"
        manifest.extend([f"originais/{funnel}.zip;1;6", f"originais/{calls}.zip;1;1000"])
        steps = [("01", 4), ("04a", 4), ("05", 2), ("06", 4), ("09a", 1), ("10", 3)]
        (data / f"{funnel}.csv").write_text(
            "# teste\n"
            * 4
            + "mes,fluxo,cliente_id,cliente,servidor_id,servidor,ordem_da_etapa,etapa,"
            "nome_da_etapa,papel,base,requisicoes\n"
            + "".join(
                f"{month},pagamento,a,,b,B,{i},{code},Etapa,CLIENT,PAYMENTS,{value}\n"
                for i, (code, value) in enumerate(steps, 1)
            ),
            encoding="utf-8",
        )
        (data / f"{calls}_recorte_btg_nu.csv").write_text(
            "# teste\n" * 4 + "data,base,cliente_id,cliente,servidor_id,servidor,endpoint,desfecho,"
            "classe_de_erro,chamadas\n"
            + f"{month}-01,pcm_reports_payments,a,A,b,B,/payments/v5/consents,success,,1\n"
            * 2,
            encoding="utf-8",
        )
    (root / MANIFEST).write_text("\n".join(manifest) + "\n", encoding="utf-8")
    checksums(root)
    return data


def replace(path, old, new):
    content = path.read_text(encoding="utf-8")
    assert old in content
    path.write_text(content.replace(old, new), encoding="utf-8")


def test_active_history_and_replay(tmp_path):
    data = make_kit(tmp_path)
    db = tmp_path / "test.duckdb"
    first = load(data, db)
    assert [s["linhas"] for s in first] == [2, 6, 2, 6]
    assert load(data, db) == first
    assert first[0]["cobertura"] == "parcial"
    assert first[0]["cliente_id"] == "a" and first[0]["servidor_id"] == "b"
    assert first[1]["arquivo"] == f"entrada/{FUNNEL}"
    assert first[1]["bytes"] == (data / FUNNEL).stat().st_size

    snapshot = (data / FUNNEL).read_bytes()
    replace(data / FUNNEL, "PAYMENTS,3", "PAYMENTS,0")
    checksums(tmp_path)
    with pytest.raises(ValueError, match="sem mudança de versão"):
        load(data, db)
    replace(tmp_path / MANIFEST, ";1;6", ";2;6")
    checksums(tmp_path)
    second = load(data, db)
    assert [s["versao"] for s in second] == [1, 2, 1, 2]
    assert second[1]["sha256"] != first[1]["sha256"]

    # Voltar a ler o kit antigo preserva a edição mais recente.
    (data / FUNNEL).write_bytes(snapshot)
    replace(tmp_path / MANIFEST, ";2;6", ";1;6")
    checksums(tmp_path)
    assert load(data, db) == second
    with duckdb.connect(db, read_only=True) as con:
        assert con.sql("SELECT count(*) FROM historico_funil").fetchone() == (24,)
        assert con.sql("SELECT count(*) FROM funil").fetchone() == (12,)
        assert con.sql("SELECT count(*) FROM funil WHERE etapa='01'").fetchone() == (2,)
        assert con.sql("SELECT sum(requisicoes) FROM funil WHERE etapa='10'").fetchone() == (3,)
        assert con.sql("SELECT sum(chamadas), count(*) FROM chamadas").fetchone() == (4, 4)
        assert sources(con) == second


def test_failure_rolls_back_whole_batch(tmp_path):
    data = make_kit(tmp_path)
    db = tmp_path / "test.duckdb"
    first = load(data, db)
    replace(tmp_path / MANIFEST, ";1;", ";2;")
    replace(data / CALLS.replace("10_", "11_"), "success,,1", "success,client,1")
    checksums(tmp_path)
    with pytest.raises(ValueError, match="classe"):
        load(data, db)
    with duckdb.connect(db, read_only=True) as con:
        assert sources(con) == first
        assert con.sql("SELECT count(*) FROM revisoes").fetchone() == (4,)
        assert con.sql("SELECT count(*) FROM historico_funil").fetchone() == (12,)


@pytest.mark.parametrize(
    "filename,old,new,message",
    [
        (FUNNEL, "# teste", "teste", "comentários"),
        (FUNNEL, "mes,fluxo,", "mes,", "Cabeçalho"),
        (FUNNEL, "PAYMENTS,3", "PAYMENTS,-1", "contagem"),
        (FUNNEL, "PAYMENTS,3", "PAYMENTS,1.5", "contagem"),
        (FUNNEL, "PAYMENTS,3", "PAYMENTS,", "obrigatório vazio"),
        (FUNNEL, "PAYMENTS,3", "PAYMENTS,5", "acima de 04a"),
        (FUNNEL, "2026-10,", "2026-09,", "Período"),
        (FUNNEL, "01,Etapa", "1,Etapa", "etapa"),
        (FUNNEL, "01,Etapa", "99,Etapa", "etapa"),
        (CALLS, "success,,1", "success,,-2", "contagem"),
        (CALLS, "success,,1", "error,,1", "classe"),
        (CALLS, "success,,1", "desconhecido,,1", "desfecho"),
    ],
)
def test_invalid_data_even_with_matching_hash(tmp_path, filename, old, new, message):
    data = make_kit(tmp_path)
    replace(data / filename, old, new)
    checksums(tmp_path)
    with pytest.raises(ValueError, match=message):
        load(data, tmp_path / "test.duckdb")


def test_truncated_or_missing_file(tmp_path):
    data = make_kit(tmp_path)
    db = tmp_path / "test.duckdb"
    path = data / FUNNEL
    path.write_bytes(b"".join(path.read_bytes().splitlines(keepends=True)[:-1]))
    with pytest.raises(ValueError, match="SHA-256"):
        load(data, db)
    checksums(tmp_path)
    with pytest.raises(ValueError, match="truncado"):
        load(data, db)
    path.unlink()
    with pytest.raises(ValueError, match=FUNNEL):
        load(data, db)


def test_duplicate_funnel_key_is_rejected(tmp_path):
    data = make_kit(tmp_path)
    replace(data / FUNNEL, "05,Etapa", "06,Etapa")
    checksums(tmp_path)
    with pytest.raises(ValueError, match="(?i)duplicate key"):
        load(data, tmp_path / "test.duckdb")


def test_zero_is_a_valid_count(tmp_path):
    data = make_kit(tmp_path)
    db = tmp_path / "test.duckdb"
    for value in (1, 2, 3, 4):
        replace(data / FUNNEL, f"PAYMENTS,{value}", "PAYMENTS,0")
    checksums(tmp_path)
    load(data, db)
    with duckdb.connect(db, read_only=True) as con:
        assert con.sql(
            "SELECT requisicoes FROM funil WHERE mes='2026-10' AND etapa='04a'"
        ).fetchone() == (0,)
