"""Aceite offline da Sprint 01 com os quatro CSVs reais e os gabaritos externos."""

import csv
import hashlib
import json
import os
import shutil
from pathlib import Path

import duckdb
import pytest

from flowwatch.contracts import Query
from flowwatch.ingest import load, sources
from flowwatch.report import markdown
from flowwatch.service import catalog, investigate

pytestmark = pytest.mark.real
BTG = "0bd0b05e-ce18-5105-bbe9-ddf16a79eff9"
NU = "926e3037-a685-553c-afa3-f7cb46ff8084"
ITAU = "9c721898-9ce0-50f1-bf85-05075557850b"
MONTHS = ("2026-10", "2026-11")


@pytest.fixture(scope="module")
def kit():
    if not os.getenv("FLOWWATCH_KIT"):
        pytest.skip("Dados reais não executados. Defina FLOWWATCH_KIT com a raiz do kit.")
    return Path(os.environ["FLOWWATCH_KIT"]).resolve(strict=True)


def reference(kit, name):
    with (kit / "referencia" / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, delimiter=";"))


def check_database(db, metadata, root):
    assert len(metadata) == 4
    assert {(s["kind"], s["mes"], s["versao"], s["linhas"]) for s in metadata} == {
        ("funil", "2026-10", 3, 61161),
        ("funil", "2026-11", 15, 66303),
        ("chamadas", "2026-10", 3, 321),
        ("chamadas", "2026-11", 7, 312),
    }
    for source in metadata:
        path = Path(source["arquivo"])
        assert not path.is_absolute()
        data = (root / "entrada" / path.name).read_bytes()
        assert source["bytes"] == len(data)
        assert source["sha256"] == hashlib.sha256(data).hexdigest()
        assert source["cobertura"]
    with duckdb.connect(str(db), read_only=True) as con:
        assert sources(con) == metadata
        assert con.sql("select count(*) from funil").fetchone() == (127464,)
        assert con.sql("select count(*) from chamadas").fetchone() == (633,)


@pytest.fixture(scope="module")
def database(kit, tmp_path_factory):
    root = tmp_path_factory.mktemp("sem_gabaritos")
    for name in ("entrada", "fontes"):
        shutil.copytree(kit / name, root / name)
    shutil.copyfile(kit / "SHA256SUMS.txt", root / "SHA256SUMS.txt")
    db = root / "flowwatch.duckdb"
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(root)
        patch.delenv("FLOWWATCH_KIT")
        metadata = load(root / "entrada", db)
        check_database(db, metadata, root)
        yield db


@pytest.fixture(scope="module")
def nu(database):
    return investigate(database, Query(BTG, NU, *MONTHS))


def test_daily_failures_demo_only_covers_payments(database):
    filters = dict(start="2026-09", end="2026-11")
    for base in ("security", "clients", "credit_portability", "payments"):
        result = catalog(database, "daily-failures", dict(filters, base="pcm_reports_" + base))
        status = "observed" if base == "payments" else "out_of_scope"
        assert [p["status"] for p in result["periods"]] == ["missing_file", status, status]
        assert bool(result["rows"]) == (base == "payments")


def test_no_empty_stage_evidence_at_high_cutoff(database, nu):
    result = investigate(database, Query(BTG, NU, *MONTHS, cutoff=10000))
    assert result["stages"] == []
    assert result["comparisons"] == nu["comparisons"]
    assert result["volume"] == nu["volume"]
    assert result["ranking"]["cutoff"] == 10000
    assert not result["narrative"]["hypotheses"]
    assert "S" not in result["evidence"]
    assert any("[S" in h for h in nu["narrative"]["hypotheses"])
    assert any("autenticação" in h for h in nu["narrative"]["hypotheses"])


def test_one_pair_per_initiator_at_default_cutoff(database):
    # O maior mínimo mensal determina se existe algum detentor elegível.
    with duckdb.connect(database, read_only=True) as con:
        pairs = con.execute(
            """
            WITH pairs AS (
                SELECT cliente_id, servidor_id, min(requisicoes) AS minimum,
                       sum(requisicoes) AS total
                FROM funil WHERE fluxo='pagamento' AND etapa='04a' AND mes IN (?,?)
                GROUP BY ALL HAVING count(*)=2
            )
            SELECT cliente_id, servidor_id, minimum FROM pairs
            QUALIFY row_number() OVER (
                PARTITION BY cliente_id ORDER BY minimum DESC, total DESC, servidor_id
            ) = 1
        """,
            MONTHS,
        ).fetchall()
    assert len(pairs) == 34
    assert sum(minimum < 500 for _, _, minimum in pairs) == 13
    for client, server, minimum in pairs:
        result = investigate(database, Query(client, server, *MONTHS))
        assert bool(result["stages"]) == (minimum >= 500)
        assert json.loads(json.dumps(result, allow_nan=False)) == result
        text = markdown(result)
        assert "Entre os 0" not in text
        if minimum < 500:
            assert "S" not in result["evidence"] and "[S" not in text
            assert "Nenhum detentor" in text and not result["narrative"]["hypotheses"]


def test_reimport_and_rebuild_without_references(database):
    root = database.parent
    assert not (root / "referencia").exists()
    cases = [Query(BTG, server, *MONTHS) for server in (NU, ITAU)]
    first = [investigate(database, query) for query in cases]
    for result in first:
        for key in ("schema_version", "filters", "sources", "evidence", "queries", "narrative"):
            assert result[key]
        assert json.loads(json.dumps(result, allow_nan=False)) == result
    for db in (database, root / "rebuilt.duckdb"):
        check_database(db, load(root / "entrada", db), root)
        assert [investigate(db, query) for query in cases] == first


def test_evidence_links_and_replay(database, nu):
    files = {s["arquivo"]: s["kind"] for s in nu["sources"]}
    targets = {f"/comparisons/{key}" for key in nu["comparisons"]}
    targets.update({"/stages", "/ranking", "/technical", "/volume"})
    assert targets <= {e["result"] for e in nu["evidence"].values()}
    for evidence in nu["evidence"].values():
        assert evidence["formula"] and evidence["unit"]
        assert evidence["months"] == list(MONTHS)
        assert evidence["query"] in nu["queries"]
        assert {files[path] for path in evidence["sources"]} == {evidence["query"]}
        for pointer in (evidence["result"], evidence["filters"], *evidence["inputs"]):
            value = nu
            for part in pointer.removeprefix("/").split("/"):
                value = value[int(part)] if isinstance(value, list) else value[part]
            assert value is not None, pointer
    with duckdb.connect(str(database), read_only=True) as con:
        funnel = nu["queries"]["funil"]
        observations = con.execute(funnel["sql"], funnel["params"]).fetchall()
        pairs = {(m, stage): n for m, group, _, _, stage, n in observations if group == "pair"}
        assert pairs["2026-11", "10"] == 3651
        assert pairs["2026-11", "04a"] == 5524
        calls = nu["queries"]["chamadas"]
        actual = con.execute(calls["sql"], calls["params"]).fetchall()
        assert [(d.isoformat(), s, f) for d, s, f in actual] == [
            (d["date"], d["success"], d["failures"]) for d in nu["technical"]["daily"]
        ]


def test_comparisons_against_published_counts(kit, nu):
    rows = {(r["recorte"], r["mes"]): r for r in reference(kit, "01_funil.csv")}
    groups = {
        "pair": "BTG_Nu",
        "initiator": "BTG_total",
        "without_server": "BTG_demais",
        "others_to_server": "Outros_Nu",
        "ecosystem": "Ecossistema",
        "without_pair": "Ecossistema_sem_par",
    }
    for key, label in groups.items():
        group = nu["comparisons"][key]
        for month, period in zip(MONTHS, group["periods"], strict=True):
            row = rows[label, month]
            for stage in (
                "01",
                "02",
                "03",
                "04a",
                "04b",
                "05",
                "06",
                "07",
                "08",
                "09a",
                "09b",
                "10",
            ):
                assert period["stages"][stage] == int(row[stage])
            assert (period["y"], period["n"]) == (int(row["10"]), int(row["04a"]))
            assert period["rate"] == pytest.approx(period["y"] / period["n"], abs=1e-12)
        before, after = group["periods"]
        assert group["delta_y"] == after["y"] - before["y"]
        assert group["delta_pp"] == pytest.approx((after["rate"] - before["rate"]) * 100, abs=1e-10)
        assert group["relative_change"] == pytest.approx(after["rate"] / before["rate"] - 1)


def test_ranking_reference_and_stage_contrast(kit, nu):
    ranking = nu["ranking"]
    expected = reference(kit, "02_parceiros_btg.csv")
    assert len(ranking["rows"]) == 11
    for row, ref in zip(ranking["rows"], expected, strict=True):
        assert row["id"] == ("other" if ref["servidor_id"] == "outros" else ref["servidor_id"])
        for key in ("n0", "n1", "y0", "y1"):
            assert row[key] == int(ref[key])
        columns = {
            "rate0": "taxa0",
            "rate1": "taxa1",
            "weight0": "peso0",
            "weight1": "peso1",
            "rate_pp": "efeito_taxa_pp",
            "mix_pp": "efeito_composicao_pp",
        }
        for key, col in columns.items():
            assert row[key] == pytest.approx(float(ref[col].replace(",", ".")), abs=1e-10)
    assert ranking["coverage"] == pytest.approx([1 - 3462 / 32702, 1 - 1939 / 19502])
    assert ranking["rate_pp"] == pytest.approx(-1.970482, abs=1e-6)
    assert ranking["mix_pp"] == pytest.approx(-0.121267, abs=1e-6)
    stages = {row["id"]: row for row in nu["stages"]}
    assert len(stages) == 10
    assert all(row["05"] < 0 for row in stages.values())
    assert sum(row["rate1"] > row["rate0"] for row in ranking["rows"] if row["id"] != "other") == 3
    for stage, old, new in (("05", 8806, 3787), ("06", 7772, 4400), ("07", 6904, 3803)):
        assert stages[NU][stage] == pytest.approx((new / 5524 - old / 8806) * 100)


@pytest.mark.parametrize(("cutoff", "count"), [(500, 11), (100, 15)])
def test_cutoff_does_not_change_totals(database, cutoff, count):
    result = investigate(database, Query(BTG, NU, *MONTHS, cutoff=cutoff))
    ranking = result["ranking"]
    rows = ranking["rows"]
    assert len(rows) == count
    assert ranking["cutoff"] == cutoff
    assert rows[0]["id"] == NU
    assert sum(row["id"] == "other" for row in rows) == 1
    assert all(min(r["n0"], r["n1"]) >= cutoff for r in rows if r["id"] != "other")
    for key, expected in (("n0", 32702), ("n1", 19502), ("y0", 23667), ("y1", 13706)):
        assert sum(row[key] for row in rows) == expected
    for key in ("rate_pp", "mix_pp"):
        assert sum(row[key] for row in rows) == pytest.approx(ranking[key], abs=1e-10)
    assert ranking["rate_pp"] + ranking["mix_pp"] == pytest.approx(
        (13706 / 19502 - 23667 / 32702) * 100, abs=1e-10
    )


def test_calendar_and_scenario(nu):
    volume = nu["volume"]
    assert [(p["start"], p["end"], p["weeks"]) for p in volume["periods"]] == [
        ("2026-09-26", "2026-10-30", 5),
        ("2026-10-31", "2026-11-27", 4),
    ]
    assert [p["n_week"] for p in volume["periods"]] == pytest.approx([1761.2, 1381])
    assert [p["y_week"] for p in volume["periods"]] == pytest.approx([1279.4, 912.75])
    expected = 5524 * 6397 / 8806
    assert volume["expected"] == pytest.approx(expected, abs=1e-10)
    assert volume["duration"] == pytest.approx(-1279.4)
    assert volume["intensity"] == pytest.approx(expected - 5117.6)
    assert volume["difference"] == pytest.approx(3651 - expected, abs=1e-10)
    assert volume["conversion"] == pytest.approx(volume["difference"])


def test_daily_calendar_and_reconciliation(kit, nu):
    tech = nu["technical"]
    assert tech["available"] is True
    days = reference(kit, "03_diario_btg_nu_consents_v5.csv")
    assert len(tech["daily"]) == 61
    for day, ref in zip(tech["daily"], days, strict=True):
        assert day["date"] == ref["data"]
        assert day["success"] == int(ref["sucessos"])
        assert day["failures"] == int(ref["falhas"])
        assert day["valid"] == int(ref["validas"])
    assert [(w["failures"], w["valid"]) for w in tech["civil"]] == [(10, 7765), (7, 5511)]
    oct_window, nov_window = tech["cohorts"]
    assert oct_window["matches_funnel"] is None
    assert nov_window["matches_funnel"] is True
    assert oct_window["missing"] == [f"2026-09-{day}" for day in range(26, 31)]
    assert nov_window["missing"] == []
    assert [
        (w["start"], w["end"], w["valid"], w["success"], w["failures"]) for w in tech["comparable"]
    ] == [
        ("2026-10-03", "2026-10-30", 7053, 7043, 10),
        ("2026-10-31", "2026-11-27", 5536, 5529, 7),
    ]
    steps = nu["comparisons"]["pair"]["periods"][1]["stages"]
    assert nov_window["valid"] == steps["01"] == 5536
    assert nov_window["success"] == steps["02"] == 5529
    assert nov_window["failures"] == 7


def test_itau_has_no_call_coverage(database):
    result = investigate(database, Query(BTG, ITAU, *MONTHS))
    pair = result["comparisons"]["pair"]
    assert [(p["y"], p["n"]) for p in pair["periods"]] == [(2896, 4052), (1667, 2076)]
    assert pair["delta_y"] == -1229
    assert pair["delta_pp"] == pytest.approx(8.83, abs=0.01)
    tech = result["technical"]
    assert tech["available"] is False
    assert tech["reason"]
    for key in ("daily", "cohorts", "comparable", "civil"):
        assert tech[key] == []


def test_observed_zero_denominator_is_not_a_zero_rate(database):
    result = investigate(database, Query(BTG, "9294c0e8-ab01-5614-942d-97f261fe3454", *MONTHS))
    pair = result["comparisons"]["pair"]
    old, new = pair["periods"]
    assert old["rate"] == 0.5
    assert new["n"] == new["y"] == 0
    assert new["rate"] is None and new["reason"]
    assert pair["delta_pp"] is None
