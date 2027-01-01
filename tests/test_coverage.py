"""R03. A falta de observações não identifica quais fontes foram consultadas."""

from dataclasses import replace

import duckdb

from flowwatch.report import markdown
from flowwatch.service import investigate


def test_coverage_without_matching_route(local_case):
    db, q = local_case
    with duckdb.connect(db) as con:
        con.execute("UPDATE historico_chamadas SET endpoint='/payments/v5/consents/other'")
    result = investigate(db, q)
    assert len([s for s in result["sources"] if s["kind"] == "chamadas"]) == 2
    technical = result["technical"]
    assert not technical["available"] and not technical["daily"]
    assert [row["status"] for row in technical["coverage"]] == [
        "missing_file",
        "no_records",
        "no_records",
    ]
    assert "T" not in result["evidence"]
    md = markdown(result)
    assert "Sem registros do par na rota" in md and "[T]" not in md


def test_client_errors_are_observed_with_zero_valid_calls(local_case):
    db, q = local_case
    with duckdb.connect(db) as con:
        con.execute("""
            UPDATE historico_chamadas SET desfecho='error', classe_de_erro='client'
            WHERE data='2026-10-01'
        """)
    result = investigate(db, q)
    tech = result["technical"]
    assert tech["daily"][0]["valid"] == 0
    assert tech["civil"][0]["failure_rate"] is None
    assert "2026-10-01" not in tech["civil"][0]["missing"]
    october = tech["coverage"][1]
    assert october["status"] == "observed" and october["observed_days"] == 1
    assert october["zero_valid_dates"] == ["2026-10-01"]
    assert october["source"] in result["evidence"]["T"]["sources"]
    assert "Zero chamadas válidas em 2026-10-01" in markdown(result)


def test_distant_months_only_include_the_two_query_windows(local_case):
    db, q = local_case
    with duckdb.connect(db) as con:
        con.execute("UPDATE historico_funil SET mes='2027-02' WHERE mes='2026-11'")
        con.execute("UPDATE revisoes SET mes='2027-02' WHERE mes='2026-11' AND kind='funil'")
        con.execute("""
            INSERT INTO revisoes
            SELECT * REPLACE ('2027-01' AS mes, 'janeiro.csv' AS arquivo) FROM revisoes
            WHERE mes='2026-11' AND kind='chamadas'
        """)
        con.execute("""
            INSERT INTO historico_chamadas
            SELECT * EXCLUDE (new_day) REPLACE (new_day AS data)
            FROM (SELECT * FROM historico_chamadas LIMIT 1)
            CROSS JOIN (VALUES (DATE '2027-01-01'), (DATE '2027-01-30')) d(new_day)
        """)
    result = investigate(db, replace(q, after="2027-02"))
    assert [s["mes"] for s in result["sources"] if s["kind"] == "chamadas"] == [
        "2026-10",
        "2027-01",
    ]
    coverage = result["technical"]["coverage"]
    assert [(row["start"], row["end"], row["status"]) for row in coverage] == [
        ("2026-09-26", "2026-09-30", "missing_file"),
        ("2026-10-01", "2026-10-31", "observed"),
        ("2027-01-30", "2027-01-31", "observed"),
        ("2027-02-01", "2027-02-28", "missing_file"),
    ]
    assert coverage[2]["observed_days"] == 1
    assert "janeiro.csv" in result["evidence"]["T"]["sources"]
