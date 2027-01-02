"""Casos mínimos para relações sem cobertura, mudanças de composição e calendário."""

import json
from dataclasses import replace
from datetime import date

import duckdb
import pytest

from flowwatch.analysis import _calendar, analyze
from flowwatch.contracts import MissingCoverage, Query
from flowwatch.service import investigate

Q = Query("a", "b", "2024-02", "2024-03", cutoff=10)


@pytest.fixture
def con():
    with duckdb.connect() as db:
        db.execute("""
            CREATE TABLE funil (mes VARCHAR, fluxo VARCHAR, cliente_id VARCHAR,
                servidor_id VARCHAR, servidor VARCHAR, etapa VARCHAR, requisicoes BIGINT,
                base VARCHAR DEFAULT 'PAYMENTS');
            CREATE TABLE chamadas (data DATE, base VARCHAR, cliente_id VARCHAR, servidor_id VARCHAR,
                endpoint VARCHAR, desfecho VARCHAR, classe_de_erro VARCHAR, chamadas BIGINT);
        """)
        yield db


def add(con, server, before, after, client="a", flow="pagamento"):
    rows = []
    for month, counts in [(Q.before, before), (Q.after, after)]:
        if counts is not None:
            for step, n in zip(("04a", "10"), counts, strict=True):
                rows.append((month, flow, client, server, server.upper(), step, n))
    con.executemany("INSERT INTO funil VALUES (?,?,?,?,?,?,?,DEFAULT)", rows)


@pytest.mark.parametrize("bad_step", ["04a", "10", "both"])
def test_incompatible_pair_cannot_change_payment_analysis(local_case, bad_step):
    db, q = local_case
    other = "00000000-0000-4000-8000-000000000003"
    with duckdb.connect(db) as con:
        con.execute("""
            UPDATE historico_funil SET
                base=CASE WHEN etapa='10' THEN 'PAYMENTS/SECURITY'
                          WHEN etapa IN ('05','06') THEN 'HYBRID' ELSE base END,
                requisicoes=CASE etapa WHEN '04a' THEN 100 WHEN '10' THEN 50
                                       WHEN '05' THEN 80 ELSE requisicoes END
        """)
    expected = investigate(db, q)
    with duckdb.connect(db) as con:
        con.execute(
            """
            INSERT INTO historico_funil
            SELECT * REPLACE (
                $other AS servidor_id,
                CASE WHEN etapa IN ('04a','10') AND ($step='both' OR etapa=$step)
                     THEN 'CLIENTS' ELSE base END AS base,
                CASE WHEN etapa='10' THEN IF(mes=$first,20,90)
                     WHEN etapa='05' THEN IF(mes=$first,80,10)
                     ELSE requisicoes END AS requisicoes
            ) FROM historico_funil
        """,
            dict(other=other, step=bad_step, first=q.before),
        )
        assert con.sql("SELECT count(*) FROM funil").fetchone() == (24,)
    with pytest.raises(MissingCoverage, match="04a e 10"):
        investigate(db, replace(q, server=other))
    result = investigate(db, q)
    for key in ("comparisons", "ranking", "stages", "volume", "narrative"):
        assert result[key] == expected[key]
    for group in ("pair", "initiator", "ecosystem"):
        comparison = result["comparisons"][group]
        assert comparison["delta_pp"] == 0
        for period in comparison["periods"]:
            assert (period["rate"], period["stages"]["05"]) == (0.5, 80)


def test_payment_steps_cannot_be_combined_across_months_or_flows(con):
    add(con, "b", (100, 20), (100, 90))
    add(con, "b", (100, 50), (100, 50), flow="outro")
    con.execute(
        """
        UPDATE funil SET base='CLIENTS' WHERE fluxo='pagamento'
        AND ((mes=? AND etapa='04a') OR (mes=? AND etapa='10'))
    """,
        [Q.before, Q.after],
    )
    with pytest.raises(MissingCoverage, match=Q.before):
        analyze(con, Q)
    con.execute("UPDATE funil SET base='PAYMENTS' WHERE mes=?", [Q.before])
    with pytest.raises(MissingCoverage, match=Q.after):
        analyze(con, Q)


def test_group_ratio_and_volume_decomposition(con):
    add(con, "b", (20, 10), (10, 7))
    add(con, "c", (80, 8), (40, 10))
    add(con, "b", (10, 4), (10, 8), client="d")
    add(con, "b", (40, 40), (50, 50), flow="outro")
    result = analyze(con, Q)
    comp = result["comparisons"]
    assert comp["initiator"]["periods"][0]["rate"] == 18 / 100
    assert comp["without_server"]["periods"][0]["rate"] == 8 / 80
    assert comp["others_to_server"]["periods"][1]["rate"] == 0.8
    assert comp["without_pair"]["periods"][1]["rate"] == 18 / 50
    assert comp["ecosystem"]["periods"][1]["rate"] == 25 / 60
    assert comp["pair"]["relative_change"] == pytest.approx(0.4)
    assert comp["pair"]["delta_pp"] == pytest.approx(20)
    volume = result["volume"]
    # Passagem de quatro para cinco semanas com redução de intensidade.
    assert [volume[step] for step in volume["order"]] == pytest.approx([2.5, -7.5, 2])
    assert volume["difference"] == 2
    assert volume["periods"][1]["n_week"] == 2
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_pool_exits_and_entries_before_dividing(con):
    add(con, "b", (10, 8), (10, 9))
    add(con, "c", (4, 4), None)
    add(con, "d", None, (20, 0))
    add(con, "e", (6, 1), (10, 6))
    ranking = analyze(con, Q)["ranking"]
    other, partner = ranking["rows"]
    assert partner["id"] == "b"
    assert other["id"] == "other"
    assert (other["rate0"], other["rate1"]) == (0.5, 0.2)
    assert ranking["coverage"] == [0.5, 0.25]
    assert ranking["rate_pp"] + ranking["mix_pp"] == pytest.approx(100 * (15 / 40 - 13 / 20))


def test_one_sided_residual_allocates_only_composition(con):
    add(con, "b", (10, 5), (10, 5))
    add(con, "c", None, (10, 7))
    result = analyze(con, Q)
    ranking = result["ranking"]
    residual = next(row for row in ranking["rows"] if row["id"] == "other")
    assert residual["rate0"] is None and residual["reason"]
    assert residual["rate_pp"] == 0
    assert residual["mix_pp"] == 35
    assert ranking["mix_pp"] == pytest.approx(10)
    assert result["comparisons"]["without_server"]["periods"][0]["n"] is None


def test_no_denominator_and_no_observations_are_distinct(con):
    add(con, "b", (0, 0), (2, 0))
    result = analyze(con, Q)
    pair = result["comparisons"]["pair"]
    old, new = pair["periods"]
    assert old["rate"] is None and old["reason"]
    assert new["rate"] == 0 and not new["reason"]
    assert pair["delta_pp"] is None
    assert result["ranking"]["coverage"] == [None, 0]
    assert result["ranking"]["rate_pp"] is None
    assert result["volume"]["expected"] is None
    assert result["volume"]["difference"] is None
    with pytest.raises(ValueError, match="cobertura"):
        analyze(con, replace(Q, server="other-id"))


def test_unknown_funnel_stage_is_not_zero(con):
    add(con, "b", (4, 2), (1, 1))
    con.execute("DELETE FROM funil WHERE etapa='10'")
    with pytest.raises(ValueError, match="04a"):
        analyze(con, Q)


@pytest.mark.parametrize(
    ("month", "start", "end"),
    [
        ("2024-02", "2024-01-27", "2024-02-23"),
        ("2024-03", "2024-02-24", "2024-03-29"),
        ("2024-06", "2024-06-01", "2024-06-28"),
        ("2025-01", "2024-12-28", "2025-01-31"),
    ],
)
def test_friday_calendar(month, start, end):
    assert _calendar(month)[2:] == (date.fromisoformat(start), date.fromisoformat(end))


def test_only_exact_pair_endpoint_and_class_count(con):
    add(con, "b", (10, 1), (10, 2))
    endpoint = "/payments/v5/consents"
    group = "pcm_reports_payments"
    con.executemany(
        "INSERT INTO chamadas VALUES ('2024-02-29',?,'a',?,?,?,?,?)",
        [
            (group, "b", endpoint, "success", "", 1),
            (group, "b", endpoint, "success", "", 2),
            (group, "b", endpoint, "error", "server", 1),
            (group, "b", endpoint, "error", "client", 20),
            (group, "c", endpoint, "success", "", 30),
            ("other", "b", endpoint, "success", "", 40),
            (group, "b", endpoint + "/id", "success", "", 50),
        ],
    )
    tech = analyze(con, Q)["technical"]
    assert tech["daily"] == [dict(date="2024-02-29", valid=4, success=3, failures=1)]
    assert tech["civil"][0]["failure_rate"] == 0.25
    assert tech["civil"][1]["valid"] is None
    assert tech["cohorts"][0]["valid"] is None
    assert tech["cohorts"][1]["valid"] == 4
    assert tech["cohorts"][1]["matches_funnel"] is None
    assert len(tech["cohorts"][1]["missing"]) == 34
