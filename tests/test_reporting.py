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
