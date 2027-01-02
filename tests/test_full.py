"""Edições sintéticas para exercitar falhas e reprocessamento sem o kit."""

import hashlib
from pathlib import Path
from zipfile import ZipFile

import duckdb
import pytest

from flowwatch.full import load_full

CALLS = "chamadas-entre-instituicoes"
FUNNEL = "funil-de-conversao"
HEADER = {
    CALLS: "data,base,cliente_id,cliente,servidor_id,servidor,endpoint,desfecho,classe_de_erro,chamadas",
    FUNNEL: "mes,fluxo,cliente_id,cliente,servidor_id,servidor,ordem_da_etapa,etapa,nome_da_etapa,papel,base,requisicoes",
}
CALL = "2026-10-31,pcm_reports_payments,001,,002,,/rota,success,,0"
PAYMENT = "2026-10,pagamento,001,,002,,4,04a,Início,CLIENT,PAYMENTS,0"
FINISH = "2026-10,pagamento,001,,002,,12,10,Fim,SERVER,PAYMENTS,0"


def package(
    root,
    rows,
    *,
    version=1,
    kind=CALLS,
    count=None,
    header=None,
    extra=False,
    wrong_type=False,
    summary="",
):
    folder = root / "originais"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"2026-10_{kind}.zip"
    count = count or len(rows)
    data = "#\n" * 4 + (header or HEADER[kind]) + "\n" + "\n".join(rows) + "\n"
    types = dict(data="data", ordem_da_etapa="inteiro", chamadas="inteiro", requisicoes="inteiro")
    if wrong_type:
        types["data"] = "texto"
    fields = "\n".join(f"{c}  {types.get(c, 'texto')}  descrição" for c in HEADER[kind].split(","))
    dictionary = (
        summary
        + f"""Mês de referência 2026-10
Dados até 2026-10-31
Versão do arquivo {version}
Arquivo gerado em 2026-11-03T13:00:00Z
Apuração do mês 2026-11-02T00:00:00Z
{path.stem}.csv {len(data.encode())} bytes
{fields}
Linhas {count}
"""
    )
    with ZipFile(path, "w") as archive:
        archive.writestr("LEIA-ME.txt", dictionary)
        archive.writestr(path.stem + ".csv", data)
        archive.writestr(path.stem + ".jsonl", "representação alternativa ignorada")
        if extra:
            archive.writestr("../fora", "fora")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return (
        f"originais/{path.name};{version};{count};2026-11-03T13:00:00Z;{digest};"
        f"https://dados.openfinancebrasil.org.br/arquivos/{path.name}"
    )


def manifest(root, *entries):
    (root / "manifesto.csv").write_text(
        "arquivo;versao;linhas;data_geracao_utc;sha256_do_zip;origem\n" + "\n".join(entries),
        encoding="utf-8",
    )


def test_preserve_duplicates_null_zero_text_and_bigint(tmp_path):
    db = tmp_path / "d'água.duckdb"
    rows = [CALL, CALL, CALL.replace("success,,0", "error,client,4000000000")]
    manifest(tmp_path, package(tmp_path, rows), package(tmp_path, [PAYMENT, FINISH], kind=FUNNEL))
    active = load_full(tmp_path, db, collected_at="2026-11-04")
    assert load_full(tmp_path, db) == active
    for source in active:
        store = Path(str(db) + ".files")
        original = (tmp_path / source["arquivo"]).read_bytes()
        assert (store / source["bronze"]).read_bytes() == original
        assert source["bytes"] == len(original)
        with ZipFile(tmp_path / source["arquivo"]) as archive:
            assert (store / source["dicionario"]).read_bytes() == archive.read("LEIA-ME.txt")
        assert source["coletado_em"] == "2026-11-04"
        assert source["apurado_em"] == "2026-11-02T00:00:00Z"
        assert source["gerado_em"] == "2026-11-03T13:00:00Z"
        assert source["dados_ate"] == "2026-10-31"
    with duckdb.connect(db, read_only=True) as con:
        assert con.execute(
            "SELECT cliente_id, cliente, servidor_id, servidor, classe_de_erro, chamadas "
            "FROM chamadas ORDER BY chamadas"
        ).fetchall() == [("001", None, "002", None, None, 0)] * 2 + [
            ("001", None, "002", None, "client", 4_000_000_000)
        ]
        assert con.execute("SELECT etapa, requisicoes FROM funil ORDER BY etapa").fetchall() == [
            ("04a", 0),
            ("10", 0),
        ]


def test_rollback_quarantine_retry_and_older_revision(tmp_path):
    db = tmp_path / "db"
    store = tmp_path / "db.files"
    manifest(tmp_path, package(tmp_path, [CALL]))
    initial = load_full(tmp_path, db)[0]
    manifest(
        tmp_path,
        package(tmp_path, [CALL, CALL], version=2),
        package(tmp_path, [PAYMENT, FINISH, FINISH], kind=FUNNEL),
    )
    with pytest.raises(ValueError, match="Etapa repetida"):
        load_full(tmp_path, db)
    with duckdb.connect(db, read_only=True) as con:
        assert con.execute("SELECT versao, linhas FROM revisoes_integrais").fetchall() == [(1, 1)]
        assert con.execute("SELECT versao FROM chamadas").fetchall() == [(1,)]
        assert con.execute("SELECT * FROM funil").fetchall() == []
    assert list((store / "silver").rglob("*.parquet")) == [store / initial["parquet"]]
    bad = next((store / "quarentena").glob("*/original.zip"))
    assert bad.read_bytes() == (tmp_path / f"originais/2026-10_{FUNNEL}.zip").read_bytes()
    assert "Etapa repetida" in bad.with_name("motivo.txt").read_text(encoding="utf-8")

    second = next((tmp_path / "originais").glob("*chamadas*.zip"))
    manifest(tmp_path, (tmp_path / "manifesto.csv").read_text().splitlines()[1])
    revised = load_full(tmp_path, db)
    assert revised[0]["versao"] == 2
    manifest(tmp_path, package(tmp_path, [CALL], version=2))
    with pytest.raises(ValueError, match="sem mudança de versão"):
        load_full(tmp_path, db)

    second.write_bytes((store / initial["bronze"]).read_bytes())
    manifest(
        tmp_path,
        f"{initial['arquivo']};1;1;{initial['gerado_em']};{initial['sha256']};{initial['origem']}",
    )
    assert load_full(tmp_path, db) == revised
    with duckdb.connect(db, read_only=True) as con:
        assert con.execute("SELECT versao FROM chamadas").fetchall() == [(2,), (2,)]
        assert con.execute("SELECT count(*) FROM revisoes_integrais").fetchone() == (2,)


@pytest.mark.parametrize(
    "bad",
    [
        CALL.replace("2026-10", "2026-11"),
        CALL.replace("10-31", "10-32"),
        CALL.replace("10-31", "10-30"),
        CALL.replace("pcm_reports_payments", "outra"),
        CALL.replace("success", "error"),
        CALL.replace("success", "outro"),
        CALL.replace("success,,", "success,client,"),
        CALL.replace("001", ""),
        CALL.replace("/rota", " "),
        CALL.replace("/rota", "rota"),
        CALL[:-1],
        CALL[:-1] + "-1",
        CALL[:-1] + "1.5",
        CALL[:-1] + "9223372036854775808",
    ],
)
def test_invalid_calls(tmp_path, bad):
    manifest(tmp_path, package(tmp_path, [bad]))
    with pytest.raises(ValueError, match=CALLS):
        load_full(tmp_path, tmp_path / "db")
    assert not (tmp_path / "db.files/silver").exists()


@pytest.mark.parametrize(
    "bad",
    [
        FINISH.replace("pagamento", "outro"),
        FINISH.replace("2026-10", "2026-11"),
        FINISH.replace("SERVER", "outro"),
        FINISH.replace("12,10", "12,010"),
        FINISH.replace("12,10", "1,10"),
        FINISH[:-1] + "1",
    ],
)
def test_invalid_funnel(tmp_path, bad):
    manifest(tmp_path, package(tmp_path, [PAYMENT, bad], kind=FUNNEL))
    with pytest.raises(ValueError, match=FUNNEL):
        load_full(tmp_path, tmp_path / "db")


def test_zip_schema_and_manifest(tmp_path):
    db = tmp_path / "db"
    for args, message in [
        ({"count": 2}, "Contagem divergente"),
        ({"header": "errado"}, "Cabeçalho inválido"),
        ({"extra": True}, "Membros do ZIP"),
        ({"wrong_type": True}, "tipos divergentes"),
    ]:
        manifest(tmp_path, package(tmp_path, [CALL], **args))
        with pytest.raises(ValueError, match=message):
            load_full(tmp_path, db)
    assert not list(tmp_path.rglob("fora"))
    entry = package(tmp_path, [CALL])
    for line, message in [
        (entry.replace("originais/", "../"), "Arquivo inválido"),
        (entry.replace(";1;1;", ";2;1;"), "LEIA-ME"),
        (entry.replace("https:", "http:"), "Origem inválida"),
        (entry.replace("13:00:00Z", "12:00:00Z"), "LEIA-ME"),
        (entry + "\n" + entry, "repetida"),
    ]:
        manifest(tmp_path, line)
        with pytest.raises(ValueError, match=message):
            load_full(tmp_path, db)
    manifest(tmp_path, entry)
    with pytest.raises(ValueError):
        load_full(tmp_path, db, collected_at="2026-11-31")
    next((tmp_path / "originais").glob("*.zip")).write_bytes(b"alterado")
    with pytest.raises(ValueError, match="SHA-256"):
        load_full(tmp_path, db)
