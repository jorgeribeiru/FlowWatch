"""Execuções offline. O portal simulado entrega apenas ZIPs sintéticos."""

import hashlib
import json
import os
import shutil
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

import duckdb
import httpx
import pytest
from test_full import CALL, CALLS, FINISH, FUNNEL, PAYMENT, manifest, package

from flowwatch.api import create_app
from flowwatch.cli import main
from flowwatch.collection import _lock, _save, coverage, sync
from flowwatch.full import load_full
from flowwatch.portal import HOME
from flowwatch.service import catalog, verify


class Portal:
    def __init__(self, root):
        self.folder = root
        self.files = {}
        self.fail = set()
        self.requests = []
        self.revise(1)

    def revise(self, version, **kwargs):
        name = package(self.folder, [CALL] * version, version=version, **kwargs).split(";")[0]
        self.files[CALLS] = (self.folder / name).read_bytes(), f'"v{version}"'

    def page(self, url):
        return "".join(f'<a href="/arquivos/2026-10_{name}.zip">link</a>' for name in self.files)

    def _get(self, url):
        dataset = url.rsplit("_", 1)[1][:-4]
        if dataset in self.fail:
            raise OSError("HTTP 404 no portal")
        return self.files[dataset]

    def probe(self, url):
        data, etag = self._get(url)
        return dict(size=len(data), etag=etag, modified=None)

    def download(self, url, part, *, etag=None):
        self.requests.append((url, etag))
        data, current = self._get(url)
        same = bool(current and current == etag)
        if not same:
            part.write_bytes(data)
        return dict(size=len(data), etag=current, modified=None, unchanged=same)


@pytest.mark.parametrize("response", ["304", "200", "older", "offline"])
def test_restore_republishes_latest_local_revision(tmp_path, monkeypatch, response):
    db = tmp_path / "base.duckdb"
    backup = tmp_path / "antes.duckdb"
    site = Portal(tmp_path)
    first = site.files[CALLS]
    sync(db, http=site)
    shutil.copyfile(db, backup)
    site.revise(2)
    with monkeypatch.context() as patch:
        patch.setattr("flowwatch.collection._now", lambda: "2026-11-04T03:00:00+00:00")
        original = sync(db, http=site)["rows"][0]["original"]
    if response == "200":
        site.files[CALLS] = site.files[CALLS][0], None
        # Antes da R04 a data ficava somente na fotografia da fonte ativa.
        sync(db, http=site)
        path = tmp_path / "base.duckdb.files/coleta/estado.json"
        state = json.loads(path.read_text(encoding="utf-8"))
        [row] = state["rows"].values()
        for edition in [row["original"], *row["editions"].values()]:
            del edition["collected"]
        path.write_text(json.dumps(state), encoding="utf-8")
    elif response == "older":
        site.files[CALLS] = first
    elif response == "offline":
        site.files.clear()
    shutil.copyfile(backup, db)
    assert verify(db)["rows"] == 1
    result = sync(db, http=site)
    assert result["recovered"] == 1 and not result["failed"]
    assert not result["unchanged"]
    assert result["rows"][0]["version"] == 2
    if response in ("304", "200"):
        assert (result["downloaded_bytes"] == 0) == (response == "304")
    verified = verify(db)
    assert verified["rows"] == 2
    [source] = verified["sources"]
    assert source["coletado_em"] == "2026-11-04"
    assert source["origem"] == original["origin"]
    assert source["sha256"] == original["sha256"]
    again = sync(db, http=site)
    assert again["recovered"] == 0 and again["rows"][0]["version"] == 2
    if response != "offline":
        assert again["unchanged"] == 1
    with duckdb.connect(db, read_only=True) as con:
        assert con.sql("SELECT count(*) FROM revisoes_integrais").fetchone() == (2,)


def test_failed_recovery_keeps_previous_edition_and_rejects_same_version_conflict(tmp_path):
    db = tmp_path / "base.duckdb"
    backup = tmp_path / "antes.duckdb"
    site = Portal(tmp_path)
    sync(db, http=site)
    shutil.copyfile(db, backup)
    site.revise(2)
    latest = sync(db, http=site)["rows"][0]["original"]
    path = tmp_path / "base.duckdb.files" / latest["path"]
    saved = path.read_bytes()
    shutil.copyfile(backup, db)
    path.write_bytes(b"danificado")
    failed = sync(db, http=site)
    assert failed["failed"] == 1 and "recuperação" in failed["rows"][0]["reason"]
    assert verify(db)["rows"] == 1
    path.write_bytes(saved)
    changed = package(tmp_path, [CALL], version=2).split(";")[0]
    site.files[CALLS] = (tmp_path / changed).read_bytes(), '"different"'
    conflict = sync(db, http=site)
    assert conflict["failed"] == 1 and "sem mudança de versão" in conflict["rows"][0]["reason"]
    assert verify(db)["rows"] == 2 and path.read_bytes() == saved


def test_restore_refuses_conflicting_history_before_advancing(tmp_path):
    db = tmp_path / "base.duckdb"
    backup = tmp_path / "antes.duckdb"
    site = Portal(tmp_path)
    old = sync(db, http=site)["rows"][0]["original"]
    shutil.copyfile(db, backup)
    site.revise(2)
    sync(db, http=site)
    shutil.copyfile(backup, db)
    path = tmp_path / "base.duckdb.files/coleta/estado.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    [row] = state["rows"].values()
    row["editions"][old["sha256"]]["sha256"] = "0" * 64
    path.write_text(json.dumps(state), encoding="utf-8")
    result = sync(db, http=site)
    assert result["failed"] == 1 and "Conflito" in result["rows"][0]["reason"]
    assert result["recovered"] == 0 and verify(db)["rows"] == 1


@pytest.mark.parametrize("response", ["conflict", "identical", "unknown_date", "latest"])
def test_restored_catalog_protects_intermediate_editions(tmp_path, monkeypatch, response):
    db = tmp_path / "base.duckdb"
    backup = tmp_path / "v1.duckdb"
    site = Portal(tmp_path)
    for version in (1, 2, 3):
        site.revise(version)
        now = f"2026-11-0{version}T03:00:00+00:00"
        monkeypatch.setattr("flowwatch.collection._now", lambda now=now: now)
        result = sync(db, http=site)
        assert result["changed"] == 1
        if version == 1:
            shutil.copyfile(db, backup)
        if version == 2:
            saved = site.files[CALLS]
            original = result["rows"][0]["original"]
    shutil.copyfile(backup, db)
    monkeypatch.setattr("flowwatch.collection._now", lambda: "2026-11-04T03:00:00+00:00")
    digest = original["sha256"]
    store = tmp_path / "base.duckdb.files"
    if response == "conflict":
        name = package(tmp_path, [CALL], version=2).split(";")[0]
        site.files[CALLS] = (tmp_path / name).read_bytes(), '"other"'
    elif response != "latest":
        site.files[CALLS] = saved
        if response == "unknown_date":
            path = store / "coleta/estado.json"
            state = json.loads(path.read_text(encoding="utf-8"))
            [row] = state["rows"].values()
            del row["editions"][digest]["collected"]
            assert row["active"]["sha256"] == digest
            del row["active"]["collected"]
            path.write_text(json.dumps(state), encoding="utf-8")

    result = sync(db, http=site)
    [row] = result["rows"]
    assert result["recovered"] == 1 and row["version"] == 3
    assert len(row["editions"]) == 3 and row["editions"][digest]["origin"] == original["origin"]
    assert (store / original["path"]).read_bytes() == saved[0]
    expected_date = None if response == "unknown_date" else "2026-11-02"
    assert row["editions"][digest].get("collected") == expected_date
    with duckdb.connect(db, read_only=True) as con:
        versions = con.sql(
            "SELECT sha256, coletado_em FROM revisoes_integrais WHERE versao=2"
        ).fetchall()
    if response == "conflict":
        assert result["failed"] == 1 and not versions
        rejected = store / "coleta/quarentena" / (row["rejected_sha256"] + ".zip")
        assert rejected.read_bytes() == site.files[CALLS][0]
        assert "v2" in rejected.with_suffix(".txt").read_text(encoding="utf-8")
        site.revise(4)
        assert sync(db, http=site)["rows"][0]["version"] == 4
    else:
        assert result["failed"] == 0 and row["last_success"].startswith("2026-11-04")
        assert versions == ([] if response == "latest" else [(digest, expected_date)])
    replay = sync(db, http=site)
    assert not replay["recovered"] and replay["unchanged"] == 1
    assert verify(db)["rows"] == (4 if response == "conflict" else 3)


def test_preview_revisions_rollbacks_and_unavailable_month(tmp_path):
    db = tmp_path / "history.duckdb"
    site = Portal(tmp_path)
    plan = sync(db, http=site, preview=True)
    assert plan["files"] == 1 and plan["known_bytes"] == len(site.files[CALLS][0])
    assert plan["free_bytes"] > 0 and not site.requests and not db.exists()
    first = sync(db, http=site)
    assert first["changed"] == 1 and first["rows"][0]["version"] == 1
    replay = sync(db, http=site)
    assert replay["unchanged"] == 1 and replay["downloaded_bytes"] == 0
    assert site.requests[-1][1] == '"v1"'
    site.revise(2)
    updated = sync(db, http=site)
    row = updated["rows"][0]
    assert row["version"] == 2 and len(row["editions"]) == 2
    assert row["validated"] and row["preserved"]
    assert verify(db)["rows"] == 2
    site.revise(3, wrong_type=True)
    failed = sync(db, http=site)
    assert failed["failed"] == 1 and failed["rows"][0]["version"] == 2
    assert failed["downloaded_bytes"] == len(site.files[CALLS][0])
    rejected = failed["rows"][0]["rejected_sha256"]
    assert (
        tmp_path / f"history.duckdb.files/coleta/quarentena/{rejected}.zip"
    ).read_bytes() == site.files[CALLS][0]
    site.fail.add(CALLS)
    failure = sync(db, http=site)["rows"][0]
    assert "404" in failure["reason"] and failure["validated"]
    assert failure["last_success"] == row["last_success"]
    site.files.clear()
    empty = sync(db, http=site)
    assert empty["issues"] and empty["rows"][0]["validated"]
    assert empty["rows"] == [failure]  # O catálogo ilegível não substitui a última tentativa.
    assert verify(db)["rows"] == 2
    site.fail.clear()
    site.revise(3)
    assert sync(db, http=site)["rows"][0]["version"] == 3
    with duckdb.connect(db, read_only=True) as con:
        assert con.sql("SELECT count(*) FROM revisoes_integrais").fetchone() == (3,)


def test_unknown_dataset_preserved_despite_another_failure(tmp_path):
    db = tmp_path / "collection.duckdb"
    site = Portal(tmp_path)
    site.fail.add(CALLS)
    other = tmp_path / "other.zip"
    with ZipFile(other, "w") as z:
        z.writestr("LEIA-ME.txt", "Versão do arquivo 7\nDados até 2026-10-15")
        z.writestr("dados.csv", "a,b")
    site.files["outro"] = (other.read_bytes(), None)
    first = sync(db, http=site)
    assert first["failed"] == first["changed"] == 1
    row = coverage(db, dataset="outro")["rows"][0]
    assert row["status"] == "preserved" and row["version"] == 7
    assert row["preserved"] and not row["validated"] and not row["indicators"]
    assert row["dados_ate"] == "2026-10-15" and row["last_success"]
    again = sync(db, http=site, dataset="outro")
    assert again["unchanged"] == 1 and again["downloaded_bytes"] == other.stat().st_size
    assert len(list(tmp_path.glob("*.files/coleta/originais/*.zip"))) == 1
    (tmp_path / "collection.duckdb.files" / row["original"]["path"]).unlink()
    missing = coverage(db, dataset="outro")["rows"][0]
    assert missing["status"] == "failed" and not missing["preserved"]
    assert sync(db, http=site, dataset="outro")["rows"][0]["preserved"]
    site.fail.clear()
    sync(db, http=site, dataset=CALLS)
    assert len(coverage(db)["rows"]) == 2
    assert coverage(db, start="2026-11")["rows"] == []


@pytest.mark.parametrize("name", ["consentimentos", "chamadas-de-apis"])
def test_institutional_archives_are_versioned_without_enabling_metrics(tmp_path, name):
    db = tmp_path / "family.duckdb"
    site = Portal(tmp_path)
    site.files.clear()
    path = tmp_path / "original.zip"

    def receive(version, day):
        dictionary = f"Versão do arquivo {version}\nDados até 2026-10-{day}"
        with ZipFile(path, "w") as archive:
            archive.writestr("LEIA-ME.txt", dictionary)
        site.files[name] = path.read_bytes(), None
        return sync(db, http=site), hashlib.sha256(dictionary.encode()).hexdigest()

    result, digest = receive(1, 12)
    [row] = result["rows"]
    assert row["preserved"] and not row["validated"] and not row["indicators"]
    assert row["original"]["dictionary_sha256"] == digest
    assert row["original"]["reference_month"] is None
    assert row["methodology"]["partial"]
    assert sync(db, http=site)["unchanged"] == 1
    rejected, _ = receive(1, 17)
    assert rejected["failed"] == 1 and len(rejected["rows"][0]["editions"]) == 1
    revised, _ = receive(2, 30)
    [latest] = revised["rows"]
    assert len(latest["editions"]) == 2 and latest["version"] == 2
    assert all(edition["preserved"] for edition in latest["editions"].values())
    method = latest["methodology"]
    if name == "consentimentos":
        assert method["aggregation"] == "snapshot" and not method["partial"]
        assert (method["window_start"], method["window_end"]) == ("2026-09-26", "2026-10-30")
    else:
        assert method["aggregation"] == "sum_single_role" and method["partial"]
        assert (method["window_start"], method["window_end"]) == ("2026-10-01", "2026-10-31")
    assert not db.exists()


@pytest.mark.parametrize("name", ["consentimentos", "chamadas-de-apis"])
@pytest.mark.parametrize("prior", [False, True])
def test_reference_month_checked_before_reserving_version(tmp_path, monkeypatch, name, prior):
    db = tmp_path / "month.duckdb"
    store = tmp_path / "month.duckdb.files"
    site = Portal(tmp_path)
    path = tmp_path / "edition.zip"

    def offer(version, reference, until=""):
        with ZipFile(path, "w") as archive:
            archive.writestr(
                "LEIA-ME.txt",
                f"Mês de referência  {reference} (31 dias)\nVersão do arquivo {version}\n{until}",
            )
            archive.writestr("dados.csv", "data\n")
        data = path.read_bytes()
        site.files = {name: (data, None)}
        return data, hashlib.sha256(data).hexdigest()

    if prior:
        with monkeypatch.context() as patch:
            patch.setattr("flowwatch.collection._now", lambda: "2026-10-01T12:00:00+00:00")
            first, digest = offer(1, "2026-10", "Dados até 2026-09-30")
            [before] = sync(db, http=site)["rows"]
            assert before["version"] == 1 and before["methodology"]["partial"]

    version = 2 if prior else 1
    wrong, rejected = offer(version, "2026-11", "Dados até 2026-11-30" if prior else "")
    [bad] = sync(db, http=site)["rows"]
    assert bad["status"] == "failed" and bad["rejected_sha256"] == rejected
    quarantine = store / "coleta" / "quarentena" / f"{rejected}.zip"
    assert quarantine.read_bytes() == wrong
    assert quarantine.with_suffix(".txt").read_text(encoding="utf-8") == bad["reason"]
    assert "2026-10" in bad["reason"] and "2026-11" in bad["reason"]
    if prior:
        assert bad["editions"] == before["editions"] and bad["original"] == before["original"]
        assert bad["last_success"] == before["last_success"]
    else:
        assert not bad.get("editions") and bad["methodology"]["partial"] is None

    correct, accepted = offer(version, "2026-10", "Dados até 2026-10-30")
    [row] = sync(db, http=site)["rows"]
    assert row["version"] == version and row["status"] == "preserved"
    assert row["original"]["reference_month"] == "2026-10"
    assert row["methodology"]["partial"] == (name == "chamadas-de-apis")
    assert not row["indicators"] and not row["validated"]
    assert sync(db, http=site)["unchanged"] == 1
    [saved] = coverage(db)["rows"]
    assert set(saved["editions"]) == ({digest, accepted} if prior else {accepted})
    assert (store / saved["original"]["path"]).read_bytes() == correct
    if prior:
        assert (store / saved["editions"][digest]["path"]).read_bytes() == first
        assert saved["editions"][digest]["collected"] == "2026-10-01"


def test_first_rejected_csv_allows_recovery_in_empty_database(tmp_path):
    db = tmp_path / "new.duckdb"
    site = Portal(tmp_path)
    invalid = package(tmp_path, [CALL], header="novo_esquema").split(";")[0]
    site.files[CALLS] = (tmp_path / invalid).read_bytes(), '"broken"'
    failure = sync(db, http=site)
    assert failure["failed"] == 1
    assert not coverage(db)["rows"][0]["validated"]
    site.revise(1)
    assert sync(db, http=site)["rows"][0]["validated"]
    assert verify(db)["rows"] == 1


def test_sync_cannot_replace_demo(local_case, tmp_path):
    db, _ = local_case
    with pytest.raises(ValueError, match="banco integral"):
        sync(db, http=Portal(tmp_path))
    assert verify(db)["rows"] == 16


def test_transient_inventory_lock_and_permanent_failure(tmp_path, monkeypatch):
    path = tmp_path / "estado.json"
    _save(path, {"revision": 1})
    replace = Path.replace
    attempts = []

    def blocked(source, target):
        attempts.append(target)
        if len(attempts) != 3:
            raise PermissionError
        return replace(source, target)

    monkeypatch.setattr(Path, "replace", blocked)
    monkeypatch.setattr("flowwatch.collection.time.sleep", lambda _: None)
    _save(path, {"revision": 2})
    with pytest.raises(PermissionError):
        _save(path, {"revision": 3})
    assert attempts == [path] * 7
    assert json.loads(path.read_text(encoding="utf-8")) == {"revision": 2}


def test_locks_scope_and_disk_guard(tmp_path, monkeypatch):
    db = tmp_path / "db"
    site = Portal(tmp_path)
    with _lock(tmp_path / "db.files" / "coleta"), pytest.raises(ValueError, match="andamento"):
        sync(db, http=site)
    with pytest.raises(ValueError, match="invertido"):
        sync(db, http=site, start="2026-11", end="2026-10")
    monkeypatch.setattr("flowwatch.collection.RESERVE", 10**20)
    assert "Espaço insuficiente" in sync(db, http=site)["rows"][0]["reason"]
    assert not site.requests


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


@pytest.mark.real
@pytest.mark.full
def test_offline_history_with_real_archives(tmp_path):
    """Transporte simulado, bytes reais. Nenhum acesso HTTP ou arquivo de controle."""
    if not os.getenv("FLOWWATCH_KIT_FULL"):
        pytest.skip("Defina FLOWWATCH_KIT_FULL para usar os quatro originais.")
    originals = Path(os.environ["FLOWWATCH_KIT_FULL"]) / "originais"

    class LocalPortal:
        def page(self, url):
            month = "2026-11" if url == HOME else "2026-10"
            return (
                f'<select name="mes"><option selected value="{month}"></option>'
                '<option value="2026-10"></option></select>'
                + "".join(
                    f'<a href="/arquivos/{p.name}">ZIP</a>' for p in originals.glob(month + "*.zip")
                )
            )

        def probe(self, url):
            path = originals / Path(urlsplit(url).path).name
            return dict(size=path.stat().st_size, etag=None, modified=None)

        def download(self, url, part, *, etag=None):
            shutil.copyfile(originals / Path(urlsplit(url).path).name, part)
            return {**self.probe(url), "unchanged": False}

    db = tmp_path / "offline.duckdb"
    site = LocalPortal()
    preview = sync(db, http=site, preview=True)
    backup = tmp_path / "outubro.duckdb"
    assert sync(db, http=site, end="2026-10")["changed"] == 2
    shutil.copyfile(db, backup)
    first = sync(db, http=site)
    assert preview["files"] == 4 and first["changed"] == first["unchanged"] == 2
    assert preview["known_bytes"] == first["downloaded_bytes"] == 92_774_338
    assert all(r["validated"] and r["preserved"] and r["indicators"] for r in first["rows"])
    assert verify(db)["rows"] == 5_101_906
    replay = sync(db, http=site)
    assert replay["unchanged"] == 4 and not replay["changed"]
    assert all(len(r["editions"]) == 1 for r in replay["rows"])
    expected = verify(db)
    assert expected["rows"] == 5_101_906
    shutil.copyfile(backup, db)
    recovered = sync(db, http=site)
    assert recovered["recovered"] == 2 and not recovered["failed"]
    assert verify(db) == expected
    assert sync(db, http=site)["unchanged"] == 4
    with duckdb.connect(db, read_only=True) as con:
        assert con.sql("SELECT count(*) FROM revisoes_integrais").fetchone() == (4,)
