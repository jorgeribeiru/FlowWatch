"""Indicadores, lacunas por conjunto e falhas de descoberta na CLI e API."""

import json

import duckdb
import httpx
import pytest
from support.archives import CALL, CALLS, FINISH, FUNNEL, PAYMENT, manifest, package
from support.portal import Portal

from flowwatch.api import create_app
from flowwatch.cli import main
from flowwatch.collection import coverage, sync
from flowwatch.full import load_full
from flowwatch.portal import HOME
from flowwatch.service import catalog, verify


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.parametrize(
    "bases", [("CLIENTS", "CLIENTS"), ("PAYMENTS", "CLIENTS"), ("CLIENTS", "PAYMENTS")]
)
def test_coverage_requires_both_payment_bases_in_the_same_pair(tmp_path, bases):
    db = tmp_path / "mixed.duckdb"
    rows = [PAYMENT[:-1] + "100", FINISH[:-1] + "20"]
    steps = [row.replace("PAYMENTS", base) for row, base in zip(rows, bases, strict=True)]
    steps += [
        row.replace("PAYMENTS", base).replace(",002,", ",003,")
        for row, base in zip(rows, reversed(bases), strict=True)
    ]
    manifest(tmp_path, package(tmp_path, steps, kind=FUNNEL))
    load_full(tmp_path, db)
    assert verify(db)["rows"] == 4
    assert coverage(db)["rows"][0]["indicators"] == ["stages"]
    assert catalog(db, "stages", {"flow": "pagamento"})["rows"]


@pytest.mark.anyio
async def test_indicators_require_payment_data_and_follow_the_active_revision(tmp_path, capsys):
    db = tmp_path / "indicadores.duckdb"
    steps = [
        row.replace(",pagamento,", ",compartilhamento-de-dados,").replace("PAYMENTS", "CLIENTS")
        for row in (PAYMENT, FINISH)
    ]
    calls = CALL.replace("/rota", "/payments/v5/consents")
    manifest(
        tmp_path,
        package(tmp_path, steps, kind=FUNNEL),
        package(tmp_path, [calls.replace("pcm_reports_payments", "pcm_reports_clients")]),
    )
    load_full(tmp_path, db)
    assert not catalog(db, "stages", {"flow": "pagamento"})["rows"]
    assert not catalog(db, "volumes", {"base": "pcm_reports_payments"})["rows"]
    assert main(["coverage", "--db", str(db)]) == 0
    cli = json.loads(capsys.readouterr().out)
    assert [r["indicators"] for r in cli["rows"]] == [["volumes"], ["stages"]]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(db)), base_url="http://local"
    ) as api:
        assert (await api.get("/coverage")).json() == cli
        assert (await api.get("/coverage?strat=2026-10")).status_code == 422

    manifest(
        tmp_path,
        package(tmp_path, [CALL], version=2),
        package(tmp_path, [PAYMENT, FINISH], kind=FUNNEL, version=2),
    )
    load_full(tmp_path, db)
    assert [r["indicators"] for r in coverage(db)["rows"]] == [["volumes"], ["stages"]]

    steps = [PAYMENT[:-1] + "2", FINISH.replace("PAYMENTS", "PAYMENTS/SECURITY")]
    manifest(
        tmp_path,
        package(tmp_path, [calls], version=3),
        package(tmp_path, steps, kind=FUNNEL, version=3),
    )
    load_full(tmp_path, db)
    expected = [["volumes", "payment_calls"], ["stages", "payment_conversion"]]
    assert [r["indicators"] for r in coverage(db)["rows"]] == expected
    with duckdb.connect(db) as con:
        con.execute("DROP TABLE indicadores_revisao")
    assert [r["indicators"] for r in coverage(db)["rows"]] == expected
    load_full(tmp_path, db)
    with duckdb.connect(db) as con:
        assert con.sql("SELECT count(*) FROM indicadores_revisao").fetchone() == (2,)
        con.sql("UPDATE revisoes_integrais SET dados_ate='2026-10-12' WHERE kind='funil'")
    assert [r["indicators"] for r in coverage(db)["rows"]] == [expected[0], ["stages"]]


@pytest.mark.anyio
async def test_family_gaps_distinguish_missing_from_unavailable(tmp_path, capsys, monkeypatch):
    class Family:
        def page(self, url):
            month = "2027-01" if url == HOME else "2026-12"
            return (
                f'<select name="mes"><option selected value="{month}"></option>'
                '<option value="2026-12"></option></select>'
                '<li data-conjunto="chamadas-de-apis"></li>'
                + ('<li data-conjunto="consentimentos"></li>' if url != HOME else "")
            )

    db = tmp_path / "family.duckdb"
    monkeypatch.setattr("flowwatch.collection.Http", Family)
    names = ["chamadas-de-apis", "consentimentos"]
    params = dict(dataset=names, start="2026-12", end="2027-01")
    plan = sync(db, preview=True, **params)
    result = sync(db, **params)
    assert result["pending"] == 4 and result["files"] == 0
    assert (
        result["gaps"]
        == plan["gaps"]
        == [dict(dataset=names[1], start="2027-01", end="2027-01", status="missing_file")]
    )
    assert all(not r["validated"] for r in result["rows"])
    assert all(r["methodology"]["partial"] is None for r in result["rows"])
    assert [r["status"] for r in result["rows"]] == ["unavailable"] * 3 + ["missing_file"]
    assert sum(r["missing"] for r in result["rows"]) == 1
    assert not coverage(db, dataset=names[0])["gaps"]
    assert coverage(db, dataset=names[1])["issues"] == result["issues"]
    args = ["coverage", "--db", str(db), "--start", "2026-12", "--end", "2027-01"]
    assert main([*args, "--dataset", names[0], "--dataset", names[1]]) == 0
    cli = json.loads(capsys.readouterr().out)
    assert cli["requested"] == params
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(db)), base_url="http://local"
    ) as api:
        assert (await api.get("/coverage", params=params)).json() == cli
        assert (await api.get("/coverage", params={"dataset": [names[0], "!"]})).status_code == 422
    historical = tmp_path / "historical.duckdb"
    period = dict(start="2026-10", end="2026-11")
    plan = sync(historical, preview=True, **period)
    actual = sync(historical, **period)
    assert actual["rows"] == []
    assert actual["gaps"] == plan["gaps"] == coverage(historical, **period)["gaps"]
    assert [gap["dataset"] for gap in actual["gaps"]] == names


class MonthlyPortal:
    failure = None

    def page(self, url):
        month = "2027-01" if url == HOME else "2026-12"
        if url != HOME:
            if self.failure == "503":
                raise OSError("HTTP 503")
            if self.failure == "empty":
                return "<html>Indisponível</html>"
            if self.failure == "wrong":
                month = "2027-01"
        return (
            f'<select name="mes"><option selected value="{month}"></option>'
            '<option value="2026-12"></option></select>'
            '<li data-conjunto="chamadas-de-apis"></li><li data-conjunto="consentimentos"></li>'
        )


@pytest.mark.anyio
@pytest.mark.parametrize("failure", ["503", "wrong", "empty"])
async def test_discovery_failure_keeps_month_and_filters(tmp_path, monkeypatch, capsys, failure):
    site = MonthlyPortal()
    db = tmp_path / "inventory.duckdb"
    monkeypatch.setattr("flowwatch.collection.Http", lambda: site)
    monkeypatch.setattr("flowwatch.collection._now", lambda: "2027-01-01T12:00:00+00:00")
    initial = sync(db)
    assert initial["pending"] == 4 and not initial["issues"]
    monkeypatch.setattr("flowwatch.collection._now", lambda: "2027-01-02T12:00:00+00:00")
    site.failure = failure
    filters = dict(start="2026-12", end="2026-12")
    args = ["--db", str(db), "--start", "2026-12", "--end", "2026-12"]
    names = ["chamadas-de-apis", "consentimentos"]
    assert main(["sync", *args, "--preview"]) == 2
    plan = json.loads(capsys.readouterr().out)
    assert not coverage(db)["issues"]
    assert main(["sync", "--db", str(db)]) == 2
    result = json.loads(capsys.readouterr().out)
    for report in (plan, result):
        assert not report["gaps"] and "2026-12" in report["issues"][0]
        assert report["inconclusive_months"] == ["2026-12"]
    assert result["rows"][:2] == initial["rows"][:2]
    assert result["rows"][2]["last_attempt"] == result["checked_at"] != initial["checked_at"]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(db)), base_url="http://local"
    ) as api:
        for datasets in ([], names[:1], names[1:], names):
            options = [arg for name in datasets for arg in ("--dataset", name)]
            assert main(["coverage", *args, *options]) == 0
            cli = json.loads(capsys.readouterr().out)
            params = dict(**filters, dataset=datasets)
            assert (await api.get("/coverage", params=params)).json() == cli
            assert cli == coverage(db, **params)
            assert cli["issues"] == plan["issues"] and not cli["gaps"]
            assert [r["dataset"] for r in cli["rows"]] == (datasets or names)
    site.failure = None
    clean = sync(db)
    assert clean["pending"] == 4 and not clean["issues"] and not clean["gaps"]
    assert not coverage(db)["issues"] and not coverage(db)["inconclusive_months"]


def test_unreadable_index_cannot_invent_rows_or_gaps(tmp_path):
    db = tmp_path / "empty.duckdb"
    site = Portal(tmp_path)
    site.files.clear()
    period = dict(dataset="consentimentos", start="2026-12", end="2026-12")
    result = sync(db, http=site, **period)
    for report in (result, coverage(db, **period)):
        assert report["catalog_unreadable"] and report["issues"]
        assert not report["rows"] and not report["gaps"]


def test_inconclusive_month_without_history_splits_real_gaps(tmp_path):
    site = MonthlyPortal()
    site.failure = "empty"
    db = tmp_path / "new.duckdb"
    filters = dict(dataset="consentimentos", start="2026-11", end="2027-02")
    plan = sync(db, http=site, preview=True, **filters)
    result = sync(db, http=site, **filters)
    assert [row["month"] for row in result["rows"]] == ["2027-01"]
    assert plan["gaps"] == result["gaps"] == coverage(db, **filters)["gaps"]
    assert [(g["start"], g["end"]) for g in plan["gaps"]] == [
        ("2026-11", "2026-11"),
        ("2027-02", "2027-02"),
    ]
    for dataset in (None, "consentimentos", ["consentimentos", "chamadas-de-apis"]):
        period = dict(dataset=dataset, start="2026-12", end="2026-12")
        for r in (sync(db, http=site, preview=True, **period), coverage(db, **period)):
            assert r["issues"] and not r["gaps"] and not r.get("items") and not r.get("rows")


def test_gaps_include_whole_missing_dataset_and_merge_consecutive_months(tmp_path):
    db = tmp_path / "coverage.duckdb"
    sync(db, http=Portal(tmp_path))
    period = dict(start="2026-09", end="2027-02")
    result = coverage(db, dataset=[CALLS, FUNNEL, CALLS], **period)
    assert result["gaps"] == [
        dict(dataset=CALLS, start="2026-09", end="2026-09", status="missing_file"),
        dict(dataset=CALLS, start="2026-11", end="2027-02", status="missing_file"),
        dict(dataset=FUNNEL, **period, status="missing_file"),
    ]
    assert len(result["rows"]) == 1
    assert coverage(db, start="2026-11", end="2027-02")["gaps"] == result["gaps"][1:2]


@pytest.mark.anyio
async def test_missing_interval_diagnostic_and_preserved_history(tmp_path, capsys, monkeypatch):
    class January:
        def page(self, url):
            return (
                '<select name="mes"><option selected value="2027-01"></option></select>'
                '<li data-mes-em-curso="true" data-conjunto="funil-de-conversao"></li>'
            )

    db = tmp_path / "isolado.duckdb"
    monkeypatch.setattr("flowwatch.collection.Http", January)
    filters = dict(dataset=FUNNEL, start="2026-10", end="2026-11")
    args = ["--db", str(db), "--dataset", FUNNEL, "--start", "2026-10", "--end", "2026-11"]
    assert main(["sync", *args, "--preview"]) == 2
    plan = json.loads(capsys.readouterr().out)
    assert plan["months"] == ["2027-01"] and not plan["items"] and not db.exists()
    assert main(["sync", *args]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["requested"] == plan["requested"] == filters
    assert result["files"] == result["downloaded_bytes"] == 0
    assert result["issues"] == plan["issues"] and result["issues"]
    assert main(["coverage", *args]) == 0
    cli = json.loads(capsys.readouterr().out)
    assert cli["issues"] == result["issues"] and not cli["rows"]
    assert not coverage(db)["issues"]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(db)), base_url="http://local"
    ) as api:
        assert (await api.get("/coverage", params=filters)).json() == cli
    manifest(tmp_path, package(tmp_path, [PAYMENT, FINISH], kind=FUNNEL))
    load_full(tmp_path, db)
    local = sync(db, **filters)
    [row] = local["rows"]
    assert local["pending"] == 1 and row["preserved"] and row["validated"]
    assert not row["listed"] and row["status"] == "unavailable"
    assert "2026-11" in local["issues"][0] and "2026-10" not in local["issues"][0]


@pytest.mark.anyio
async def test_cli_api_and_integrity_are_separate(tmp_path, capsys, monkeypatch):
    db = tmp_path / "operacional.duckdb"
    site = Portal(tmp_path)
    monkeypatch.setattr("flowwatch.collection.Http", lambda: site)
    args = ["--db", str(db)]
    assert main(["sync", *args]) == 0
    capsys.readouterr()
    assert main(["coverage", *args]) == 0
    cli = json.loads(capsys.readouterr().out)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(db)), base_url="http://local"
    ) as api:
        assert (await api.get("/coverage", params={"dataset": CALLS})).json() == cli
        assert (await api.get("/coverage?start=oops")).status_code == 422
        assert (await api.post("/coverage")).status_code == 405
        original = next(tmp_path.glob("*.files/bronze/**/original.zip"))
        original.unlink()
        assert (await api.get("/health")).status_code == 200
        assert main(["verify", *args]) == 1
        assert "Integridade" in capsys.readouterr().err
        with pytest.raises(ValueError, match="Integridade"):
            sync(db, http=site)
