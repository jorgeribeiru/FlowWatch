"""Rede, falhas diárias, conversão e reconciliação com os originais."""

import csv
import hashlib
import json
from collections import Counter
from io import TextIOWrapper
from zipfile import ZipFile

import duckdb
import pytest
from support.integral import BTG, ITAU, NU, PAYMENTS, control

from flowwatch.catalog import query_catalog
from flowwatch.collection import coverage
from flowwatch.contracts import Query
from flowwatch.service import investigate

pytestmark = [pytest.mark.real, pytest.mark.full]


def test_network_and_each_identified_role_reconcile_independently(full_db, full_kit):
    expected = {
        (r["mes"], r["grupo"]): int(r["chamadas_validas"])
        for r in control(full_kit, "grupos.csv")
        if r["conjunto"] == "chamadas"
    }
    with duckdb.connect(full_db, read_only=True) as con:
        rows = query_catalog(con, "call-balance", {})
        assert len(rows) == 8 and all(r["status"] == "confere" for r in rows)
        assert {(r["mes"], r["base"]): r["validas"] for r in rows} == expected
        for resource in ("pair-clients", "pair-servers"):
            totals = Counter()
            for row in query_catalog(con, resource, {}):
                assert row["instituicao_id"] and row["contrapartes"] > 0
                assert "sem_par" not in row and "validas_rede" not in row
                totals[row["mes"], row["base"]] += row["validas"]
            assert totals == expected
        # Totais de rede lidos independentemente nas duas tabelas dos LEIA-ME.
        for month, network, delta in [
            ("2026-10", 59_537_744_256, 78_744_755),
            ("2026-11", 58_496_519_287, 69_388_786),
        ]:
            selected = [r for r in rows if r["mes"] == month]
            assert sum(r["validas_rede"] for r in selected) == network
            assert sum(r["sem_par"] for r in selected) == delta
            assert all(r["validas"] + r["sem_par"] == r["validas_rede"] for r in selected)
        assert [r["sem_par"] for r in query_catalog(con, "call-balance", {"base": PAYMENTS})] == [
            5_846_912,
            6_329_980,
        ]


def test_daily_failures_against_original_csv(full_db, full_kit):
    route = "/payments/v5/consents"
    path = full_kit / "originais/2026-11_chamadas-entre-instituicoes.zip"
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    assert digest == "b756c88805c6816ccb919b2563e2ac5b9a9a0dacc6b486183c36a0819813db13"
    valid, errors, days = Counter(), Counter(), Counter()
    with (
        ZipFile(path) as archive,
        TextIOWrapper(archive.open(path.stem + ".csv"), encoding="utf-8-sig") as stream,
    ):
        reader = csv.reader(line for line in stream if not line.startswith("#"))
        next(reader)
        for day, base, _, _, server, _, endpoint, outcome, error, count in reader:
            if (base, endpoint) != (PAYMENTS, route):
                continue
            valid[day, server] += 0 if error == "client" else int(count)
            if outcome == "error" and error == "server":
                errors[day, server] += int(count)
                days[day] += int(count)

    filters = dict(start="2026-11", end="2026-11", base=PAYMENTS, endpoint=route)
    with duckdb.connect(full_db, read_only=True) as con:
        rows = query_catalog(con, "daily-failures", filters)
        assert len(rows) == len(valid)
        for r in rows:
            key = r["data"], r["servidor_id"]
            assert r["validas"] == valid.pop(key) and r["falhas"] == errors[key]
            assert r["falhas_dia"] == days[r["data"]] and r["falhas_mes"] == days.total()
            assert r["sha256"] == digest and r["versao"] == 7 and r["mes_fechado"]
        day = max(days, key=days.get)
        peak = max((r for r in rows if r["data"] == day), key=lambda r: r["falhas"])
        filtered = query_catalog(con, "daily-failures", dict(filters, server=peak["servidor_id"]))
    assert filtered == [r for r in rows if r["servidor_id"] == peak["servidor_id"]]
    assert (day, peak["servidor"], peak["clientes_com_falhas"]) == (
        "2026-11-03",
        "Banco do Brasil",
        21,
    )
    assert [
        (r["validas"], r["falhas"]) for r in filtered if "2026-11-02" <= r["data"] <= "2026-11-04"
    ] == [(32_559, 150), (62_960, 16_060), (51_346, 445)]
    assert (days[day], days.total()) == (16_796, 82_952)
    assert peak["taxa_falhas"] == 16_060 / 62_960
    assert peak["participacao_dia"] == 16_060 / 16_796
    assert peak["peso_dia_no_mes"] == 16_796 / 82_952


def test_pair_activity_does_not_supply_reporting_coverage(full_db):
    period = dict(start="2026-11", end="2026-11")
    with duckdb.connect(full_db, read_only=True) as con:
        balances = query_catalog(con, "call-balance", period)
        assert sum(r["validas"] for r in balances) == 58_427_130_501
        assert sum(r["sem_par"] for r in balances) == 69_388_786
    names = ["mqd", "reporte-diario", "reporte-nota"]
    result = coverage(full_db, dataset=["chamadas-entre-instituicoes", *names], **period)
    [calls] = result["rows"]
    assert calls["validated"] and calls["indicators"] == ["volumes", "payment_calls"]
    assert result["gaps"] == [dict(dataset=name, **period, status="missing_file") for name in names]
    # Diagnóstico do kit isolado, sem consulta do catálogo remoto.
    assert result["checked_at"] is None


def test_directional_pairs_routes_and_partial_subset(full_db):
    with duckdb.connect(full_db, read_only=True) as con:
        totals = con.execute(
            """
            SELECT count(DISTINCT (cliente_id, servidor_id)), count(DISTINCT endpoint),
                   count(DISTINCT (cliente_id, servidor_id)) FILTER (base=?),
                   count(DISTINCT endpoint) FILTER (base=?),
                   count(*) FILTER (base=? AND cliente_id=? AND servidor_id=?),
                   count(*) FILTER (classe_de_erro='client')
            FROM chamadas
        """,
            [PAYMENTS, PAYMENTS, PAYMENTS, BTG, NU],
        ).fetchone()
        assert totals == (4075, 109, 2370, 21, 633, 890_322)
        assert len({r["endpoint"] for r in query_catalog(con, "routes", {})}) == 109
        assert len(query_catalog(con, "routes", {"base": PAYMENTS})) == 21
        assert len(query_catalog(con, "flows", {})) == 4


@pytest.mark.parametrize(
    "holder,delta,valid,success", [(NU, -6.55024148, 5536, 5529), (ITAU, 8.82777267, 2293, 2290)]
)
def test_full_payment_evidence(full_db, holder, delta, valid, success):
    result = investigate(full_db, Query(BTG, holder, "2026-10", "2026-11"))
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert result["comparisons"]["pair"]["delta_pp"] == pytest.approx(delta, abs=1e-8)
    assert result["technical"]["available"]
    assert [item["status"] for item in result["technical"]["coverage"]] == [
        "missing_file",
        "observed",
        "observed",
    ]
    october, november = result["technical"]["cohorts"]
    assert october["missing"] == [f"2026-09-{day}" for day in range(26, 31)]
    assert october["matches_funnel"] is None
    assert (november["start"], november["end"]) == ("2026-10-31", "2026-11-27")
    assert november["missing"] == []
    assert november["matches_funnel"] is True
    assert (november["valid"], november["success"], november["failures"]) == (
        valid,
        success,
        valid - success,
    )
    files = {s["arquivo"] for s in result["sources"] if s["kind"] == "chamadas"}
    assert len(files) == 2
    assert set(result["evidence"]["T"]["sources"]) == files


def test_eight_pairs_with_calls_only_in_november(full_db):
    # Determinar os pares por ID antes de abrir os pareceres, sem usar o catálogo de cobertura.
    with duckdb.connect(full_db, read_only=True) as con:
        pairs = con.execute("""
            WITH pairs AS (
                SELECT cliente_id, servidor_id FROM funil
                WHERE fluxo='pagamento' AND mes IN ('2026-10','2026-11')
                GROUP BY cliente_id, servidor_id HAVING count(DISTINCT mes)=2
            ), hits AS (
                SELECT cliente_id, servidor_id, min(data) AS first_day
                FROM chamadas WHERE base='pcm_reports_payments' AND endpoint='/payments/v5/consents'
                  AND data BETWEEN '2026-10-01' AND '2026-11-30'
                GROUP BY cliente_id, servidor_id
            )
            SELECT cliente_id, servidor_id, total FROM (SELECT *, count(*) OVER () AS total FROM pairs)
            JOIN hits USING (cliente_id, servidor_id) WHERE first_day >= DATE '2026-11-01'
        """).fetchall()
    assert len(pairs) == 8
    for client, server, total in pairs:
        assert total == 898
        result = investigate(full_db, Query(client, server, "2026-10", "2026-11"))
        september, october, november = result["technical"]["coverage"]
        assert september["status"] == "missing_file"
        assert october["status"] == "no_records" and october["observed_days"] == 0
        assert november["status"] == "observed" and november["observed_days"] > 0
        assert result["evidence"]["T"]["sources"] == [november["source"]]
        files = [s for s in result["sources"] if s["kind"] == "chamadas"]
        assert [s["arquivo"] for s in files] == [october["source"], november["source"]]
        assert [s["sha256"] for s in files] == [october["sha256"], november["sha256"]]


def test_all_payment_pairs_in_november(full_db, full_kit):
    month = "2026-11"
    with duckdb.connect(full_db, read_only=True) as con:
        rows = query_catalog(con, "reconciliation", {"start": month, "end": month})
    pairs = {(r["cliente_id"], r["servidor_id"]): r for r in rows}
    reference = control(full_kit, "reconciliacao_2026-11.csv")
    assert len(rows) == len(pairs) == len(reference) == 1121
    assert Counter(r["reconciliacao"] for r in rows) == {
        "parcial": 869,
        "confere": 70,
        "diverge": 182,
    }
    assert sum(r["dias_com_registro"] == 28 for r in rows) == 252
    volumes = Counter()
    for row in rows:
        volumes[row["reconciliacao"]] += row["etapa04a"]
    assert volumes == {"parcial": 80_508, "confere": 101_146, "diverge": 6_039_210}
    for expected in reference:
        pair = expected["cliente_id"], expected["servidor_id"]
        actual = pairs[pair]
        for field in ("iniciador", "detentor"):
            assert (actual[field] or "") == expected[field], (pair, field)
        for field in (
            "etapa01",
            "etapa02",
            "etapa04a",
            "etapa10",
            "dias_com_registro",
            "sucessos",
            "falhas",
            "validas",
        ):
            assert actual[field] == int(expected[field]), (pair, field)
        assert actual["reconciliacao"] == expected["reconciliacao"], pair
