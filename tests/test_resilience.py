"""ZIPs sintéticos sem reproduzir ou supor um esquema físico de indicadores."""

import hashlib
import json
from io import BytesIO
from zipfile import ZipFile

import httpx
import pytest
from test_collection import Portal
from test_full import CALL, CALLS, package

from flowwatch.api import create_app
from flowwatch.cli import main
from flowwatch.collection import coverage, sync
from flowwatch.service import catalog

DAILY = ("disponibilidade-diaria", "tempo-de-resposta-diario", "sobrecarga-diaria")
SCORES = (
    "disponibilidade-nota-do-mes",
    "disponibilidade-nota-de-90-dias",
    "tempo-de-resposta-nota",
    "sobrecarga-nota",
    "nota-de-resiliencia",
)


def synthetic(version, month="2026-10", day=31, methods=()):
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr(
            "LEIA-ME.txt",
            f"Mês de referência: {month} (31 dias)\nVersão do arquivo: {version}\n"
            f"Dados até: {month}-{day}\nArquivo gerado em 2026-11-03T12:00:00Z\n"
            "Apuração do mês 2026-11-02T00:00:00Z\n",
        )
        z.writestr("exemplo.txt", "\n".join(f"{method} /rota" for method in methods))
    return stream.getvalue(), None


@pytest.mark.parametrize("name", DAILY + SCORES)
def test_service_original_history_and_windows(tmp_path, name):
    db = tmp_path / "editions.duckdb"
    portal = Portal(tmp_path)
    first = synthetic(1, day=30)
    portal.files = {name: first}
    [row] = sync(db, http=portal)["rows"]
    assert row["methodology"]["partial"] is True
    assert row["original"]["gerado_em"] == "2026-11-03T12:00:00Z"
    assert row["original"]["apurado_em"] == "2026-11-02T00:00:00Z"
    assert row["original"]["dictionary_sha256"] and row["original"]["origin"] == row["url"]
    assert "dicionário" in row["next_step"]
    for bad in (synthetic(2, month="2026-11", day=30), synthetic(1, day=28)):
        portal.files[name] = bad
        [rejected] = sync(db, http=portal)["rows"]
        assert rejected["status"] == "failed" and rejected["reason"]
        assert rejected["rejected_sha256"] == hashlib.sha256(bad[0]).hexdigest()
        assert rejected["editions"] == row["editions"]
    portal.files[name] = synthetic(2)
    [latest] = sync(db, http=portal)["rows"]
    assert latest["preserved"] and not latest["validated"] and not latest["indicators"]
    method = latest["methodology"]
    assert method["window_end"] == "2026-10-31" and method["partial"] is False
    long = name == "disponibilidade-nota-de-90-dias"
    assert method["window_start"] == ("2026-08-03" if long else "2026-10-01")
    if name in DAILY:
        assert "method" in method["grain"] and method["pair_comparison"] == "no_method_mapping"
    else:
        assert method["grain"] == ["month", "institution"] and method["unit"] == "points_0_10"
    assert sync(db, http=portal)["unchanged"] == 1
    [saved] = coverage(db)["rows"]
    assert len(saved["editions"]) == 2 and saved["version"] == 2
    assert (tmp_path / "editions.duckdb.files" / row["original"]["path"]).read_bytes() == first[0]


def test_multiple_service_methods_never_multiply_pair_counts(tmp_path):
    db = tmp_path / "methods.duckdb"
    portal = Portal(tmp_path)
    path = package(tmp_path, [CALL[:-1] + "7", CALL.replace("success,,0", "error,server,3")])
    portal.files[CALLS] = (tmp_path / path.split(";")[0]).read_bytes(), '"v1"'
    sync(db, http=portal)
    before = catalog(db, "daily-failures", {"endpoint": "/rota"})
    [row] = before["rows"]
    assert row["validas"] == 10 and row["taxa_falhas"] == 0.3
    for name in DAILY + SCORES:
        portal.files[name] = synthetic(1, methods=("GET", "POST") if name in DAILY else ())
    result = sync(db, http=portal)
    assert result["changed"] == 8 and result["unchanged"] == 1
    assert catalog(db, "daily-failures", {"endpoint": "/rota"}) == before
    assert all(not r["indicators"] for r in result["rows"] if r["dataset"] in DAILY + SCORES)


def test_previously_preserved_archive_reprocessed_when_interpreter_available(tmp_path, monkeypatch):
    """Simular a chegada do interpretador com uma fonte de contrato já conhecido."""
    db = tmp_path / "upgrade.duckdb"
    portal = Portal(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr("flowwatch.collection.KINDS", {})
        patch.setattr("flowwatch.collection._now", lambda: "2026-11-05T12:00:00+00:00")
        [old] = sync(db, http=portal)["rows"]
    assert old["preserved"] and not old["validated"] and not db.exists()
    portal.files.clear()
    result = sync(db, http=portal)
    [new] = result["rows"]
    assert result["recovered"] == 1 and result["downloaded_bytes"] == 0
    assert new["validated"] and new["active"]["collected"] == "2026-11-05"
    assert new["active"]["sha256"] == old["original"]["sha256"]
    assert sync(db, http=portal)["recovered"] == 0


@pytest.mark.anyio
async def test_coverage_of_eight_pending_sources_and_failed_rediscovery(tmp_path, capsys):
    class Site:
        def page(self, url):
            return (
                '<select name="mes"><option selected value="2027-01"></option></select>'
                + "".join(f'<li data-conjunto="{name}"></li>' for name in DAILY + SCORES)
            )

    db = tmp_path / "pending.duckdb"
    pending = sync(db, http=Site())
    assert pending["pending"] == 8 and not pending["gaps"]
    for row in pending["rows"]:
        assert row["status"] == "unavailable" and row["last_attempt"]
        assert row["methodology"]["partial"] is None and "publicar" in row["next_step"]
    empty = Portal(tmp_path)
    empty.files.clear()
    failed = sync(db, http=empty)
    assert failed["catalog_unreadable"] and not failed["gaps"]
    for old, current in zip(pending["rows"], failed["rows"], strict=True):
        assert current["last_attempt"] == old["last_attempt"]
        assert "descoberta" in current["next_step"]
    assert main(["coverage", "--db", str(db)]) == 0
    cli = json.loads(capsys.readouterr().out)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(db)), base_url="http://local"
    ) as api:
        assert (await api.get("/coverage")).json() == cli == coverage(db)
