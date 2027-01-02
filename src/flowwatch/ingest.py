"""Importação transacional dos CSVs do kit, por edição do portal."""

import csv
import hashlib
import re
from pathlib import Path

import duckdb

from .profiles import ensure_profile

MANIFEST = "fontes/manifesto_originais.csv"
DEMO_CALL_BASE = "pcm_reports_payments"
KINDS = {"funil-de-conversao": "funil", "chamadas-entre-instituicoes": "chamadas"}


def sources(con: duckdb.DuckDBPyConnection) -> list[dict]:
    rows = con.execute("SELECT * FROM fontes_ativas ORDER BY mes, kind")
    fields = [column[0] for column in rows.description]
    return [dict(zip(fields, row, strict=True)) for row in rows.fetchall()]


def _checksums(root: Path) -> dict[str, str]:
    result = {}
    for line in (root / "SHA256SUMS.txt").read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        digest, name = line.split(maxsplit=1)
        if name in result or not re.fullmatch("[0-9a-fA-F]{64}", digest):
            raise ValueError(f"SHA256SUMS.txt inválido para {name}")
        result[name] = digest.lower()
    return result


def _verify(path: Path, expected: str | None) -> None:
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"SHA-256 ausente ou divergente em {path.name}")


def _partitions(data_dir: Path):
    root = data_dir.parent
    checksums = _checksums(root)
    manifest = root / MANIFEST
    _verify(manifest, checksums.get(MANIFEST))
    expected = {name for name in checksums if name.startswith("entrada/") and name.endswith(".csv")}
    seen = set()
    with manifest.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter=";", strict=True):
            month, slug = Path(row["arquivo"]).stem.split("_", 1)
            kind = KINDS[slug]
            version, count = int(row["versao"]), int(row["linhas"])
            if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month) or min(version, count) < 1:
                raise ValueError(f"Período, versão ou contagem inválida em {row['arquivo']}")
            relative = f"entrada/{month}_{slug}.csv"
            if kind == "chamadas":
                pattern = rf"entrada/{month}_{slug}_recorte_[A-Za-z0-9_-]+\.csv"
                matches = [name for name in expected if re.fullmatch(pattern, name)]
                if len(matches) != 1:
                    raise ValueError(f"Esperado um recorte de chamadas em {month}")
                relative = matches[0]
            if relative in seen:
                raise ValueError(f"Partição repetida no manifesto: {relative}")
            seen.add(relative)
            path = data_dir / Path(relative).name
            _verify(path, checksums.get(relative))
            yield path, kind, month, version, count, checksums[relative]
    if not seen or seen != expected:
        raise ValueError("As partições do manifesto e de SHA256SUMS.txt não coincidem")


def _stage(con, path, kind):
    # Ler como texto para impedir arredondamentos implícitos e perda dos zeros iniciais.
    columns = [r[0] for r in con.execute(f"DESCRIBE historico_{kind}").fetchall()][:-1]
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for _ in range(4):
            if not stream.readline().startswith("#"):
                raise ValueError(f"{path.name} deve começar com quatro comentários")
        if next(csv.reader(stream, strict=True), []) != columns:
            raise ValueError(f"Cabeçalho inválido em {path.name}. Esperado {','.join(columns)}")
    con.execute(
        """CREATE OR REPLACE TEMP TABLE lote AS
           SELECT * FROM read_csv(?, skip=4, header=true, auto_detect=false,
                                  columns=?, delim=',', strict_mode=true)""",
        [str(path), dict.fromkeys(columns, "VARCHAR")],
    )
    optional = {"cliente", "servidor", "classe_de_erro"}
    missing = " OR ".join(f"coalesce(trim({c}), '') = ''" for c in columns if c not in optional)
    if con.execute(f"SELECT 1 FROM lote WHERE {missing} LIMIT 1").fetchone():
        raise ValueError(f"Campo obrigatório vazio em {path.name}")
    rows = con.execute("SELECT count(*) FROM lote").fetchone()[0]
    if not rows:
        raise ValueError(f"Arquivo sem registros: {path.name}")
    return rows


def _check_funnel(con, month):
    if con.execute(
        """SELECT 1 FROM lote WHERE mes <> ?
           OR NOT regexp_full_match(requisicoes, '[0-9]+')
           OR NOT regexp_full_match(ordem_da_etapa, '[0-9]+')
           OR NOT regexp_full_match(etapa, '[0-9]{2}[ab]?')
           OR (fluxo='pagamento' AND etapa NOT IN
               ('01','02','03','04a','04b','05','06','07','08','09a','09b','10'))
           OR fluxo NOT IN ('pagamento','vinculo-de-conta','pagamentos-automaticos',
                            'compartilhamento-de-dados')
           OR papel NOT IN ('CLIENT','SERVER','BOTH') LIMIT 1""",
        [month],
    ).fetchone():
        raise ValueError("Período, contagem, etapa, fluxo ou papel inválido no funil")
    # Eventos intermediários independentes, inclusive os ramos 04b e 09b.
    if con.execute(
        """SELECT cliente_id, servidor_id,
                  max(requisicoes::BIGINT) FILTER (etapa='04a') AS n,
                  max(requisicoes::BIGINT) FILTER (etapa='10') AS y
           FROM lote WHERE fluxo='pagamento' GROUP BY cliente_id, servidor_id
           HAVING n IS NULL OR y IS NULL OR y > n LIMIT 1"""
    ).fetchone():
        raise ValueError("Pagamento sem 04a ou 10, ou etapa 10 acima de 04a")


def _check_calls(con, month):
    if con.execute(
        """SELECT 1 FROM lote WHERE NOT regexp_full_match(data, '[0-9]{4}-[0-9]{2}-[0-9]{2}')
           OR left(data, 7) <> ? OR NOT regexp_full_match(chamadas, '[0-9]+')
           OR base <> ?
           OR NOT ((desfecho='success' AND classe_de_erro IS NULL)
                OR (desfecho='error' AND coalesce(classe_de_erro,'') IN ('client','server')))
           LIMIT 1""",
        [month, DEMO_CALL_BASE],
    ).fetchone():
        raise ValueError("Período, contagem, base, desfecho ou classe inválida nas chamadas")
    pairs = con.execute("SELECT DISTINCT cliente_id, servidor_id FROM lote LIMIT 2").fetchall()
    if len(pairs) != 1:
        raise ValueError("O recorte de chamadas deve identificar um único par")
    return pairs[0]


def _import(con, path, kind, month, version, count, digest):
    key = [kind, month, version]
    previous = con.execute(
        "SELECT sha256, linhas FROM revisoes WHERE kind=? AND mes=? AND versao=?", key
    ).fetchone()
    if previous:
        if previous[0] != digest or (kind == "funil" and previous[1] != count):
            raise ValueError(f"{path.name} alterado sem mudança de versão")
        return
    rows = _stage(con, path, kind)
    if kind == "funil":
        if rows != count:
            raise ValueError(f"Funil truncado ou divergente: {rows} linhas, esperadas {count}")
        _check_funnel(con, month)
        coverage, pair = "integral", (None, None)
    else:
        # A contagem do manifesto corresponde ao ZIP integral, anterior ao recorte.
        coverage, pair = "parcial", _check_calls(con, month)
    _verify(path, digest)
    con.execute(f"INSERT INTO historico_{kind} SELECT *, ? FROM lote", [version])
    con.execute(
        "INSERT INTO revisoes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [*key, f"entrada/{path.name}", digest, path.stat().st_size, rows, coverage, *pair],
    )


def load(data_dir: Path, db: Path) -> list[dict]:
    """Valida o lote inteiro antes de tornar visível qualquer edição nova."""
    try:
        db.parent.mkdir(parents=True, exist_ok=True)
        with duckdb.connect(db) as con:
            con.begin()
            ensure_profile(con, "demo")
            con.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
            for partition in _partitions(data_dir):
                _import(con, *partition)
            result = sources(con)
            con.commit()
            return result
    except (OSError, csv.Error, duckdb.Error, KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Erro na carga de {data_dir}: {exc}") from exc
