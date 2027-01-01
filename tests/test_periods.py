"""Fechamento mensal é independente da abrangência institucional do arquivo."""

import json
from dataclasses import asdict
from pathlib import Path

import duckdb
import httpx
import pytest

from flowwatch.analysis import analyze
from flowwatch.api import create_app
from flowwatch.cli import export
from flowwatch.report import markdown
from flowwatch.service import catalog, investigate


def set_dates(db, month, *, kind="funil", day=12):
    """Simular no catálogo a declaração de Dados até do LEIA-ME de cada edição."""
    with duckdb.connect(db) as con:
        con.execute("""
            CREATE TABLE datas AS
            SELECT kind, mes, versao, last_day((mes || '-01')::DATE)::VARCHAR AS dados_ate
            FROM revisoes
        """)
        con.execute(
            "UPDATE datas SET dados_ate=? WHERE kind=? AND mes=?",
            [f"{month}-{day:02d}", kind, month],
        )
        con.execute("""
            CREATE OR REPLACE VIEW fontes_ativas AS
            SELECT * FROM revisoes JOIN datas USING (kind, mes, versao)
        """)


@pytest.mark.parametrize(("month", "index"), [("2026-10", 0), ("2026-11", 1)])
def test_partial_month_suspends_dependent_results(local_case, month, index):
    db, q = local_case
    set_dates(db, month)
    result = investigate(db, q)
    until = month + "-12"
    assert result["volume"]["expected"] is None
    assert result["volume"]["periods"] == []
    assert result["ranking"]["rows"] == [] and result["stages"] == []
    assert result["funnel_coverage"][index] == dict(month=month, dados_ate=until, closed=False)
    assert result["funnel_coverage"][1 - index]["closed"] is True
    for group in result["comparisons"].values():
        assert group["delta_y"] is group["delta_pp"] is group["relative_change"] is None
        assert set(group["reach_delta_pp"].values()) == {None}
        assert until in group["reason"]
    periods = result["comparisons"]["pair"]["periods"]
    assert periods[index]["n"] == 4 and periods[index]["rate"] is None
    assert periods[1 - index]["rate"] == 0.75
    assert not result["narrative"]["hypotheses"]
    assert set(result["evidence"]).isdisjoint({"R", "S", "V"})
    assert result["technical"]["daily"] and "T" in result["evidence"]
    assert result["technical"]["coverage"][2]["dados_ate"] == "2026-11-30"
    text = markdown(result)
    assert until in text and "Funil parcial" in text
    for phrase in ("Semanas", "Cenário do par", "permaneceu estável", "Nenhum detentor"):
        assert phrase not in text
    with duckdb.connect(db, read_only=True) as con:
        assert analyze(con, q)["comparisons"] == result["comparisons"]


def test_funnel_month_closes_only_on_last_civil_day(local_case):
    db, q = local_case
    # Mesmo com 28 dias de chamadas e a última sexta-feira, o mês civil continua aberto.
    set_dates(db, q.after, day=27)
    with duckdb.connect(db) as con:
        con.execute("""
            INSERT INTO historico_chamadas
            SELECT h.* REPLACE (d::DATE AS data)
            FROM (SELECT * FROM historico_chamadas LIMIT 1) h
            CROSS JOIN generate_series(DATE '2026-10-31', DATE '2026-11-27', INTERVAL 1 DAY) t(d)
        """)
        con.execute("""
            INSERT INTO historico_funil SELECT * REPLACE ('02' AS etapa)
            FROM historico_funil WHERE etapa='01'
        """)
    result = investigate(db, q)
    cohort = result["technical"]["cohorts"][1]
    assert not cohort["missing"] and cohort["matches_funnel"] is None
    [row] = catalog(db, "reconciliation", dict(start=q.after, end=q.after))["rows"]
    assert row["dias_com_registro"] == 28 and row["reconciliacao"] == "funil_parcial"
    assert row["dados_ate"] == "2026-11-27"

    with duckdb.connect(db) as con:
        con.execute("UPDATE datas SET dados_ate='2026-11-30' WHERE mes=?", [q.after])
    closed = investigate(db, q)
    assert closed["technical"]["cohorts"][1]["matches_funnel"] is False
    assert closed["comparisons"]["pair"]["delta_pp"] == 0
    assert closed["volume"]["periods"][1]["weeks"] == 4
    assert closed["ranking"]["rows"]


def test_partial_calls_leave_funnel_unchanged(local_case):
    db, q = local_case
    original = investigate(db, q)
    assert all(p["closed"] is None for p in original["funnel_coverage"])
    set_dates(db, q.after, kind="chamadas")
    result = investigate(db, q)
    assert result["technical"]["coverage"][2]["dados_ate"] == "2026-11-12"
    assert "2026-11-12" in markdown(result)
    for key in ("comparisons", "ranking", "stages", "volume", "narrative"):
        assert result[key] == original[key]


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_partial_funnel_cli_api_parity(local_case, tmp_path, anyio_backend):
    db, q = local_case
    set_dates(db, q.after)
    paths = export(db, q, tmp_path)
    result = json.loads(Path(paths["json"]).read_text(encoding="utf-8"))
    transport = httpx.ASGITransport(app=create_app(db))
    async with httpx.AsyncClient(transport=transport, base_url="http://local") as api:
        for key in ("investigation", "comparisons", "ranking"):
            response = await api.get("/" + key, params=asdict(q))
            assert response.status_code == 200
            assert response.json() == (result if key == "investigation" else result[key])
    assert markdown(result) == Path(paths["md"]).read_text(encoding="utf-8")
