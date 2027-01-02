"""Portais e ZIPs simulados, sem supor colunas de reporte."""

import hashlib
import json

import httpx
import pytest
from test_collection import Portal
from test_resilience import synthetic

from flowwatch.api import create_app
from flowwatch.cli import main
from flowwatch.collection import coverage, sync
from flowwatch.portal import HOME
from flowwatch.reporting import obligation_rate, participation_rate, pcm_context

NAMES = ["mqd", "reporte-diario", "reporte-nota"]


class ReportingSite:
    def page(self, url):
        current = url == HOME
        month = "2027-01" if current else "2026-12"
        names = NAMES if current else NAMES[1:]
        return (
            f'<select name="mes"><option selected value="{month}"></option>'
            '<option value="2026-12"></option></select>'
            + ('<div data-mes-em-curso="true"></div>' if current else "")
            + "".join(f'<li data-conjunto="{name}"></li>' for name in names)
        )


class PartialIndex(Portal):
    """O índice e o formulário histórico podem ter disponibilidade diferente."""

    failure = None

    def page(self, url):
        if url == HOME:
            if self.failure == "503":
                raise OSError("HTTP 503")
            if self.failure == "empty":
                return ""
            return super().page(url)
        month = url.split("?mes=")[1]
        listing = f'<select name="mes"><option selected value="{month}"></option></select>'
        if month == "2026-12":
            return listing + '<li data-conjunto="mqd"></li>'
        assert month == "2026-11"
        return listing + '<a href="/arquivos/2026-11_reporte-nota.zip">ZIP</a>'


@pytest.mark.parametrize("failure", ["503", "empty"])
def test_partial_index_keeps_unseen_archive_and_recovers(tmp_path, monkeypatch, failure):
    db = tmp_path / "archive.duckdb"
    site = PartialIndex(tmp_path)
    site.files = {"mqd": synthetic(1)}
    monkeypatch.setattr("flowwatch.collection._now", lambda: "2027-01-01T12:00:00Z")
    [old] = sync(db, http=site)["rows"]
    site.failure = failure
    site.requests.clear()
    monkeypatch.setattr("flowwatch.collection._now", lambda: "2027-01-02T12:00:00Z")
    options = dict(http=site, check_months=["2026-12"])
    preview = sync(db, preview=True, **options)
    assert coverage(db)["rows"] == [old]
    result = sync(db, **options)
    for report in (preview, result, coverage(db)):
        assert report["catalog_unreadable"] and report["issues"]
        assert report["confirmed_months"] == ["2026-12"]
        assert not report["gaps"]  # novembro não foi consultado
    assert result["pending"] == 1 and not site.requests
    oct_row, dec_row = result["rows"]
    assert "descoberta" in oct_row["next_step"]
    assert oct_row == {**old, "next_step": oct_row["next_step"]}
    assert dec_row["status"] == "unavailable" and "publicar" in dec_row["next_step"]

    recheck = sync(db, recheck_known=True, **options)
    assert recheck["unchanged"] == 1 and len(site.requests) == 1
    assert recheck["rows"][0]["last_attempt"] != old["last_attempt"]
    site.failure = None
    clean = sync(db, http=site)
    assert not clean["catalog_unreadable"] and clean["unchanged"] == 1
    assert len(clean["rows"][0]["editions"]) == 1


def test_partial_index_accepts_historical_zip_and_preserves_confirmed_gaps(tmp_path):
    db = tmp_path / "history.duckdb"
    site = PartialIndex(tmp_path)
    site.failure = "503"
    site.files = {"reporte-nota": synthetic(2, month="2026-11", day=30)}
    options = dict(http=site, check_months=["2026-11", "2026-12"])
    preview = sync(db, preview=True, **options)
    result = sync(db, **options)
    assert result["catalog_unreadable"] and result["changed"] == 1
    assert result["confirmed_months"] == ["2026-11", "2026-12"]
    assert (
        result["gaps"]
        == preview["gaps"]
        == coverage(db)["gaps"]
        == [
            dict(dataset="mqd", start="2026-11", end="2026-11", status="missing_file"),
            dict(dataset="reporte-nota", start="2026-12", end="2026-12", status="missing_file"),
        ]
    )
    [row] = [r for r in result["rows"] if r["preserved"]]
    assert row["version"] == 2 and "dicionário" in row["next_step"]
    assert sync(db, **options)["unchanged"] == 1


@pytest.mark.anyio
async def test_reporting_gaps_provenance_and_parity(tmp_path, capsys):
    db = tmp_path / "pending.duckdb"
    result = sync(db, http=ReportingSite())
    assert result["pending"] == 6 and not result["files"]
    [gap] = result["gaps"]
    assert gap == dict(dataset="mqd", start="2026-12", end="2026-12", status="missing_file")
    missing, *others = result["rows"]
    assert missing["status"] == "missing_file" and "publicação" in missing["next_step"]
    assert all(r["reason"] == "Sem link publicado" for r in others[:2])
    assert all(r["reason"] == "Mês em curso" for r in others[2:])
    assert len({r["next_step"] for r in others[2:]}) == 3
    for row in result["rows"]:
        method = row["methodology"]
        assert row["last_attempt"] and not row.get("url") and not row["indicators"]
        assert not row["validated"] and not row["preserved"]
        assert method["partial"] is None and method["source"].endswith("reporte-de-informacoes")
        assert method["window_start"] == row["month"] + "-01"
        assert method["window_end"] == row["month"] + "-31"
        assert method["pair_comparison"] == "institution_only"
    mqd, daily, score = (r["methodology"] for r in others[2:])
    assert mqd["grain"] == ["day", "institution", "api_family"] and mqd["minimum"] == 0.95
    assert daily["grain"] == ["day", "institution", "endpoint", "method"]
    assert daily["roles"] == ["client", "server"]
    assert daily["minimums"] == score["status_minimums"] == dict(next_day_08=0.95, seven_days=0.99)
    assert score["grain"] == ["month", "institution"] and score["score_basis"] == "seven_days"
    assert score["index_source"] != score["source"]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(db)), base_url="http://local"
    ) as api:
        for names in ([], NAMES, NAMES[:1], NAMES[1:]):
            args = [arg for name in names for arg in ("--dataset", name)]
            assert main(["coverage", "--db", str(db), *args]) == 0
            cli = json.loads(capsys.readouterr().out)
            response = await api.get("/coverage", params={"dataset": names})
            assert response.json() == cli == coverage(db, dataset=names)
            assert cli["gaps"] == ([] if names == NAMES[1:] else [gap])


@pytest.mark.parametrize("name", NAMES)
def test_reporting_archive_revisions_and_quarantine(tmp_path, name):
    db = tmp_path / "history.duckdb"
    site = Portal(tmp_path)
    site.files = {name: synthetic(1, day=30)}
    [first] = sync(db, http=site)["rows"]
    assert first["methodology"]["partial"] and first["preserved"]
    original = first["original"]
    assert original["dictionary_sha256"] and original["origin"] == first["url"]
    assert original["gerado_em"] and original["apurado_em"] and original["collected"]
    for bad in (synthetic(1), synthetic(2, month="2026-11", day=30), (b"corrupt", None)):
        site.files[name] = bad
        [failed] = sync(db, http=site)["rows"]
        assert failed["status"] == "failed" and failed["reason"]
        assert failed["rejected_sha256"] == hashlib.sha256(bad[0]).hexdigest()
        assert failed["editions"] == first["editions"] and failed["original"] == original
        assert failed["last_success"] == first["last_success"]
    site.files[name] = synthetic(2)
    [latest] = sync(db, http=site)["rows"]
    assert latest["version"] == 2 and latest["methodology"]["partial"] is False
    assert latest["preserved"] and not latest["validated"] and not latest["indicators"]
    assert "dicionário" in latest["next_step"]
    assert len(latest["editions"]) == 2 and sync(db, http=site)["unchanged"] == 1


@pytest.mark.parametrize("damage", [True, False])
def test_first_version_check_also_reads_complete_inactive_history(tmp_path, monkeypatch, damage):
    db = tmp_path / "legacy.duckdb"
    site = Portal(tmp_path)
    with monkeypatch.context() as patch:
        # Simular inventário de antes da adoção do controle de versões.
        patch.setattr("flowwatch.reporting.REPORTING", {})
        patch.setattr("flowwatch.collection.VERSIONED", set())
        site.files = {"mqd": synthetic(1)}
        [old] = sync(db, http=site)["rows"]
        site.files["mqd"] = synthetic(2)
        sync(db, http=site)
    digest = old["original"]["sha256"]
    path = tmp_path / "legacy.duckdb.files" / old["original"]["path"]
    if damage:
        path.write_bytes(b"corrupt")
    site.files = {"mqd": synthetic(3), "reporte-nota": synthetic(1, day=29)}
    result = sync(db, http=site)
    migrated, independent = result["rows"]
    assert independent["status"] == "preserved"
    if damage:
        assert result["failed"] == 1 and digest in migrated["reason"]
        assert migrated["version"] == 2 and len(migrated["editions"]) == 2
    else:
        assert migrated["version"] == 3 and not result["failed"]
        assert all(e["version_checked"] for e in migrated["editions"].values())
        assert migrated["editions"][digest]["collected"] == old["original"]["collected"]


def test_pcm_deadlines_and_monthly_context_are_independent_of_route():
    early = [(9, 1, 10), (83, 2, 90)]
    week = [(9, 1, 10), (86, 3, 90)]
    monthly = {
        "next_day_08": participation_rate(early, "next_day_08"),
        "seven_days": participation_rate(week, "seven_days"),
    }
    for result, count in zip(monthly.values(), [95, 99], strict=True):
        assert result == dict(
            numerator=count, denominator=100, rate=count / 100, meets_minimum=True
        )
    rates = {key: result["rate"] for key, result in monthly.items()}
    official = dict(score="6.990", status="recebido")
    context = pcm_context(**official, monthly_rates=rates)
    assert context["calculated_compliance"] is True
    assert participation_rate(early[1:], "next_day_08")["rate"] == 85 / 90
    assert not participation_rate(week[1:], "seven_days")["meets_minimum"]
    assert context["published_score"] == "6.990" and context["published_status"] == "recebido"
    missing = pcm_context(**official, monthly_rates={"seven_days": 0.99})
    assert missing["missing_rates"] == ["next_day_08"] and missing["calculated_compliance"] is None
    assert missing["published_status"] == "recebido"
    rates["next_day_08"] = 0.9499
    assert pcm_context(**official, monthly_rates=rates)["calculated_compliance"] is False


@pytest.mark.parametrize("groups", [[], [(0, 0, 0)], [(1, 0, None)], [(1, 0, 1), (1, None, 2)]])
def test_undefined_pcm_is_not_zero(groups):
    result = participation_rate(groups, "next_day_08")
    assert result["rate"] is result["meets_minimum"] is None
    assert participation_rate([(0, 0, 1)], "seven_days")["rate"] == 0


@pytest.mark.parametrize("counts", [(-1, 1, 10), (1, 2, 2), (None, 3, 2), (1.5, 0, 2)])
def test_impossible_counts_are_not_pooled(counts):
    with pytest.raises(ValueError):
        participation_rate([(0, 0, 100), counts], "next_day_08")


def test_mqd_counts_one_obligation_per_day_and_family():
    obligations = {(day, "a"): day != 20 for day in range(1, 21)}
    obligations[1, "b"] = False
    routes = {"/first": "a", "/second": "a"}
    assert obligation_rate(obligations, families=list(routes.values())) == dict(
        state="observed", numerator=19, denominator=20, rate=0.95, meets_minimum=True
    )
    assert obligation_rate(obligations)["meets_minimum"] is False
    absent = obligation_rate(None)
    assert absent["state"] == "missing_data" and absent["denominator"] is None
    empty = obligation_rate({})
    assert empty["state"] == "no_obligations" and empty["denominator"] == 0
    assert empty["rate"] is absent["rate"] is None
    zero = obligation_rate({(day, "a"): False for day in range(1, 21)})
    assert zero["state"] == "observed" and zero["rate"] == 0 and not zero["meets_minimum"]
    obligations[1, "a"] = None
    assert obligation_rate(obligations)["rate"] is None
