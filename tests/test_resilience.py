"""ZIPs sintéticos sem reproduzir ou supor um esquema físico de indicadores."""

import hashlib
import json
from io import BytesIO
from zipfile import ZipFile

import httpx
import pytest
from support.archives import CALL, CALLS, package, synthetic
from support.portal import Portal

from flowwatch import collection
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


def legacy_inventory(db):
    path = db.parent / (db.name + ".files/coleta/estado.json")
    state = json.loads(path.read_text(encoding="utf-8"))
    [row] = state["rows"].values()
    for edition in [row["original"], *row["editions"].values()]:
        edition.update(version=None, dados_ate=None)
        edition.pop("apurado_em", None)
        edition.pop("gerado_em", None)
    path.write_text(json.dumps(state), encoding="utf-8")
    return path


@pytest.mark.parametrize("mode", ["direct", "200", "304", "inactive"])
def test_upgrade_reads_legacy_editions_before_accepting_a_version(tmp_path, monkeypatch, mode):
    db = tmp_path / "old.duckdb"
    name = "tempo-de-resposta-diario"
    site = Portal(tmp_path)
    data, _ = synthetic(1)
    site.files = {name: (data, '"old"' if mode == "304" else None)}
    with monkeypatch.context() as patch:
        patch.setattr("flowwatch.collection._now", lambda: "2026-11-04T12:00:00+00:00")
        [first] = sync(db, http=site)["rows"]
    original = first["original"]
    if mode == "inactive":
        site.files[name] = synthetic(2)
        sync(db, http=site)
    state = legacy_inventory(db)
    previous = state.read_bytes()
    sync(db, http=site, preview=True)
    assert coverage(db)["rows"][0]["version"] is None and state.read_bytes() == previous
    if mode in ("200", "304"):
        repeated = sync(db, http=site)
        assert repeated["unchanged"] == 1
        assert repeated["downloaded_bytes"] == (0 if mode == "304" else len(data))
        assert repeated["rows"][0]["original"] == original

    wrong, _ = synthetic(1, day=30)
    site.files[name] = (wrong, '"other"')
    [failed] = sync(db, http=site)["rows"]
    assert failed["status"] == "failed" and "v1" in failed["reason"]
    assert failed["version"] == (2 if mode == "inactive" else 1)
    assert failed["editions"][original["sha256"]] == {**original, "preserved": True}
    assert (state.parent.parent / original["path"]).read_bytes() == data
    rejected = state.parent / "quarentena" / f"{hashlib.sha256(wrong).hexdigest()}.zip"
    assert rejected.read_bytes() == wrong
    assert rejected.with_suffix(".txt").read_text(encoding="utf-8") == failed["reason"]
    assert len(failed["editions"]) == failed["version"]
    site.files[name] = synthetic(failed["version"] + 1)
    [latest] = sync(db, http=site)["rows"]
    assert latest["version"] == failed["version"] + 1
    assert latest["preserved"] and not latest["validated"] and not latest["indicators"]
    assert sync(db, http=site)["unchanged"] == 1


@pytest.mark.parametrize("damage", ["missing", "changed"])
def test_unreadable_legacy_history_stops_only_affected_dataset(tmp_path, damage):
    db = tmp_path / "old.duckdb"
    site = Portal(tmp_path)
    site.files = {DAILY[0]: synthetic(1)}
    [first] = sync(db, http=site)["rows"]
    site.files[DAILY[0]] = synthetic(2)
    sync(db, http=site)
    state = legacy_inventory(db)
    older = state.parent.parent / first["original"]["path"]
    if damage == "missing":
        older.unlink()
    else:
        older.write_bytes(synthetic(9)[0])
    site.files = {DAILY[0]: synthetic(3), DAILY[1]: synthetic(1, methods=("POST",))}
    result = sync(db, http=site)
    assert result["failed"] == result["changed"] == 1
    bad, good = result["rows"]
    assert first["original"]["sha256"] in bad["reason"]
    assert len(bad["editions"]) == 2 and good["version"] == 1


def test_metadata_reader_used_for_new_and_legacy_editions(tmp_path, monkeypatch):
    db = tmp_path / "legacy.duckdb"
    site = Portal(tmp_path)
    site.files = {DAILY[0]: synthetic(1)}
    inspect = collection._archive_metadata
    reads = []

    def record(path, item):
        reads.append(item["dataset"])
        return inspect(path, item)

    monkeypatch.setattr(collection, "_archive_metadata", record)
    assert sync(db, http=site)["changed"] == 1
    assert reads == [DAILY[0]]
    legacy_inventory(db)
    assert sync(db, http=site)["unchanged"] == 1
    assert reads == [DAILY[0], DAILY[0]]


def test_confirmed_absences_not_invented_or_reparsed(tmp_path, monkeypatch):
    db = tmp_path / "old.duckdb"
    site = Portal(tmp_path)
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("LEIA-ME.txt", "Mês de referência 2026-10\n")
    site.files = {DAILY[0]: (stream.getvalue(), '"old"')}
    sync(db, http=site)
    path = legacy_inventory(db)
    state = json.loads(path.read_text(encoding="utf-8"))
    [row] = state["rows"].values()
    for record in [row["original"], *row["editions"].values()]:
        record.pop("unreported", None)
        record["collected"] = None
    path.write_text(json.dumps(state), encoding="utf-8")
    [saved] = sync(db, http=site)["rows"]
    assert saved["version"] is saved["dados_ate"] is saved["original"]["collected"] is None
    assert saved["methodology"]["partial"] is None

    def unexpected_read(*args):
        pytest.fail("LEIA-ME já conferido")

    monkeypatch.setattr("flowwatch.collection._archive_metadata", unexpected_read)
    assert sync(db, http=site)["unchanged"] == 1


def test_conflicting_legacy_hashes_block_only_that_history(tmp_path):
    db = tmp_path / "old.duckdb"
    site = Portal(tmp_path)
    site.files = {DAILY[0]: synthetic(1)}
    sync(db, http=site)
    path = legacy_inventory(db)
    state = json.loads(path.read_text(encoding="utf-8"))
    [row] = state["rows"].values()
    other, _ = synthetic(1, day=29)
    digest = hashlib.sha256(other).hexdigest()
    other_path = path.parent / "originais" / f"{digest}.zip"
    other_path.write_bytes(other)
    row["editions"][digest] = dict(
        row["original"],
        sha256=digest,
        path=other_path.relative_to(path.parent.parent).as_posix(),
        dictionary_sha256=None,
    )
    path.write_text(json.dumps(state), encoding="utf-8")
    site.files[DAILY[0]] = synthetic(2)
    site.requests.clear()
    [failed] = sync(db, http=site)["rows"]
    assert failed["status"] == "failed" and "Conflito no histórico da v1" in failed["reason"]
    assert not site.requests and len(failed["editions"]) == 2
    assert other_path.read_bytes() == other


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
        assert method["unit"] == "points_0_10"
        check_score(name, method)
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


def check_score(name, method):
    if name == "tempo-de-resposta-nota":
        assert method["grain"] == ["month", "level", "entity"]
        assert method["levels"] == ["institution", "conglomerate", "chair"]
        assert method["pair_comparison"] == "entity_level_only"
    else:
        role = "institution" if name == "nota-de-resiliencia" else "server"
        assert method["grain"] == ["month", role]
        assert method["pair_comparison"] == f"{role}_only"
        assert "levels" not in method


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
    assert pending["rows"] == coverage(db)["rows"]
    for row in pending["rows"]:
        assert row["status"] == "unavailable" and row["last_attempt"]
        assert row["methodology"]["partial"] is None and "publicar" in row["next_step"]
        if row["dataset"] in SCORES:
            check_score(row["dataset"], row["methodology"])
        else:
            assert row["methodology"]["grain"] == ["day", "server", "endpoint", "method"]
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
