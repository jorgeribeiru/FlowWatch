"""Inventário local e sincronização sequencial das edições públicas."""

import csv
import hashlib
import re
import shutil
import tempfile
import zipfile
import zlib
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import urlsplit

import duckdb

from .. import reporting, resilience
from ..full import (
    _hash,
    check_archive_limits,
    inspect_original,
    load_full,
)
from ..ingest import KINDS
from ..portal import MONTH
from ..transfer import Http
from .diagnostics import INSTITUTIONAL, _validate, coverage
from .inventory import _load, _lock, _save, _store
from .inventory import time as time
from .planning import _plan

VERSIONED = INSTITUTIONAL | resilience.RESILIENCE | reporting.REPORTING.keys()
RESERVE = 512 * 1024**2
FAILURES = (
    OSError,
    ValueError,
    zipfile.BadZipFile,
    RuntimeError,
    zlib.error,
    EOFError,
    duckdb.Error,
)


def _now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def _publish(path, db, item, digest, history, *, recovery=None):
    filename = urlsplit(item["url"]).path.rsplit("/", 1)[-1]
    base = dict(sha256=digest, origin=item["url"], size=path.stat().st_size)
    if item["dataset"] in KINDS:
        meta = inspect_original(path, filename)
        if meta["origem"] != item["url"] or filename != f"{item['month']}_{item['dataset']}.zip":
            raise ValueError("Origem diferente da edição oficial suportada")
        if meta["sha256_do_zip"] != digest or (recovery and meta["versao"] != recovery["version"]):
            raise ValueError("Integridade ou versão divergente no original preservado")
        known = history.get(meta["versao"])
        if known and (known["sha256"] != digest or known["origin"] != item["url"]):
            raise ValueError(
                f"Conteúdo ou origem alterados sem mudança de versão (v{meta['versao']})"
            )
        collected_at = known.get("collected") if known else _now()[:10]
        with zipfile.ZipFile(path) as archive:
            csv_size = archive.getinfo(Path(filename).stem + ".csv").file_size
        if shutil.disk_usage(path.parent).free < RESERVE + path.stat().st_size + 2 * csv_size:
            raise OSError("Espaço insuficiente para converter a partição")
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            root = Path(temp)
            (root / "originais").mkdir()
            if recovery:
                # O carregador recebe uma cópia. Nunca mover a única via do Bronze.
                shutil.copyfile(path, root / meta["arquivo"])
            else:
                path.replace(root / meta["arquivo"])
            with (root / "manifesto.csv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=meta.keys(), delimiter=";")
                writer.writeheader()
                writer.writerow(meta)
            load_full(root, db, collected_at=collected_at)
        with duckdb.connect(db, read_only=True) as con:
            version, until, bronze, collected = con.execute(
                """SELECT versao, dados_ate, bronze, coletado_em FROM revisoes_integrais
                   WHERE kind=? AND mes=? AND versao=? AND sha256=?""",
                [KINDS[item["dataset"]], item["month"], meta["versao"], digest],
            ).fetchone()
        return dict(**base, version=version, dados_ate=until, path=bronze, collected=collected)

    metadata = _archive_metadata(path, item)
    number = metadata["version"]
    known = history.get(number)
    if known and known["sha256"] != digest:
        raise ValueError(f"Conteúdo alterado sem mudança de versão (v{number})")
    relative = f"coleta/originais/{digest}.zip"
    dest = _store(db) / relative
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and _hash(dest) != digest:
        raise ValueError("Original local divergente")
    path.replace(dest)
    return dict(
        **base,
        path=relative,
        **metadata,
        collected=known.get("collected") if known else _now()[:10],
    )


_ARCHIVE_FIELDS = (
    "version",
    "dados_ate",
    "gerado_em",
    "apurado_em",
    "reference_month",
    "dictionary_sha256",
)


def _archive_metadata(path, item):
    """Inspecionar um ZIP sem contrato analítico, sem movê-lo nem reservar a versão."""
    with zipfile.ZipFile(path) as archive:
        check_archive_limits(archive)
        if len(set(archive.namelist())) != len(archive.infolist()):
            raise ValueError("Membros duplicados no ZIP")
        if archive.testzip() is not None:
            raise ValueError("Falha de CRC no original")
        text = ""
        dictionary_hash = None
        if "LEIA-ME.txt" in archive.namelist():
            dictionary = archive.read("LEIA-ME.txt")
            dictionary_hash = hashlib.sha256(dictionary).hexdigest()
            text = dictionary.decode("utf-8-sig", errors="replace")
    # A janela de apuração pode atravessar meses. Só o campo explícito
    # identifica a competência, mesmo quando "Dados até" está ausente.
    references = re.findall(
        rf"(?im)^[ \t]*M[eê]s de refer[eê]ncia(?:[ \t]*:[ \t]*|[ \t]+)({MONTH})(?=\s|\(|$)",
        text,
    )
    for reference in references:
        if reference != item["month"]:
            raise ValueError(
                f"Mês de referência {reference} no LEIA-ME diverge do anunciado {item['month']}"
            )
    version = re.search(r"(?im)^[ \t]*Versão do arquivo[ \t]*:?[ \t]+(\d+)", text)
    until = re.search(r"(?im)^[ \t]*Dados até[ \t]*:?[ \t]+(\d{4}-\d{2}-\d{2})", text)
    dates = {}
    for label, field in (("Arquivo gerado em", "gerado_em"), ("Apuração do mês", "apurado_em")):
        stamp = re.search(rf"(?im)^[ \t]*{label}[ \t]*:?[ \t]+(\d{{4}}-\d\d-\d\dT\S+)", text)
        if stamp:
            try:
                datetime.fromisoformat(stamp[1])
            except ValueError:
                continue
            dates[field] = stamp[1]
    if item["dataset"] in VERSIONED and until:
        date.fromisoformat(until[1])
    metadata = dict(
        version=int(version[1]) if version else None,
        reference_month=references[0] if references else None,
        dados_ate=until[1] if until else None,
        dictionary_sha256=dictionary_hash,
        **dates,
    )
    # Distinguir ausência conferida de metadados ainda não lidos pelo coletor antigo.
    metadata["unreported"] = [k for k in _ARCHIVE_FIELDS if metadata.get(k) is None]
    if item["dataset"] in reporting.REPORTING:
        metadata["version_checked"] = True
    return metadata


def _reconcile_metadata(db, row):
    """Completar apenas o histórico legado durante a sincronização com bloqueio."""
    if row["dataset"] not in VERSIONED:
        return
    checked = {}
    updates = []
    for edition in [*row.get("editions", {}).values(), row.get("original")]:
        if not edition:
            continue
        # Antes desta família até inventários completos podiam conter datas inválidas.
        legacy = row["dataset"] in reporting.REPORTING and not edition.get("version_checked")
        if not legacy and not any(
            edition.get(k) is None and k not in edition.get("unreported", ())
            for k in _ARCHIVE_FIELDS
        ):
            continue
        digest = edition["sha256"]
        path = _store(db) / edition["path"]
        try:
            if (digest, path) not in checked:
                if _hash(path) != digest:
                    raise ValueError("SHA-256 divergente")
                checked[digest, path] = _archive_metadata(path, row)
            metadata = checked[digest, path]
            for field in _ARCHIVE_FIELDS:
                if edition.get(field) is not None and edition[field] != metadata.get(field):
                    raise ValueError(f"Campo divergente no inventário: {field}")
            updates.append((edition, metadata))
        except FAILURES as exc:
            raise ValueError(f"Falha na conferência do original legado {digest}: {exc}") from exc
    for edition, metadata in updates:
        edition.update(metadata)


def _history(row, published):
    """Cruzar todas as versões da competência, inclusive as inativas no DuckDB."""
    history = published.copy()
    if row["dataset"] not in KINDS and row["dataset"] not in VERSIONED:
        return history
    for edition in [*row.get("editions", {}).values(), row.get("original")]:
        if not edition or edition["version"] is None:
            continue
        version = edition["version"]
        known = history.get(version)
        if known and (known["sha256"] != edition["sha256"] or known["origin"] != edition["origin"]):
            raise ValueError(f"Conflito no histórico da v{version} entre hashes ou origens")
        history[version] = {
            **edition,
            "collected": (known or {}).get("collected") or edition.get("collected"),
        }
    return history


def _recover(db, row, history):
    """Reconciliar o catálogo restaurado com as edições locais antes do HTTP."""
    if not history or row["dataset"] not in KINDS:
        return False
    active = row.get("active")
    version = max(history)
    if active and active["version"] >= version:
        return False
    latest = history[version]
    source = _store(db) / latest["path"]
    item = dict(dataset=row["dataset"], month=row["month"], url=latest["origin"])
    try:
        row["active"] = _publish(source, db, item, latest["sha256"], history, recovery=latest)
    except FAILURES as exc:
        raise ValueError(f"Falha na recuperação da v{latest['version']}: {exc}") from exc
    return True


def _collect(db, http, item, row, part, output, history):
    previous = row.get("original") or row.get("active")
    if previous and item["dataset"] not in KINDS and not (_store(db) / previous["path"]).is_file():
        previous = None
    etag = None
    if previous and previous["origin"] == item["url"]:
        if _hash(_store(db) / previous["path"]) != previous["sha256"]:
            raise ValueError("Integridade do original comprometida")
        probe = item.get("probe", {})
        if all(probe.get(k) in (None, previous.get(k)) for k in ("size", "etag", "modified")):
            etag = previous.get("etag")
    size = item.get("probe", {}).get("size") or 0
    if shutil.disk_usage(part.parent).free < RESERVE + size * 2:
        raise OSError("Espaço insuficiente para o próximo arquivo")
    before = getattr(http, "received_bytes", None)
    try:
        meta = http.download(item["url"], part, etag=etag)
    finally:
        if before is not None:
            output["downloaded_bytes"] += http.received_bytes - before
    if meta["unchanged"]:
        if not etag:
            raise ValueError("Resposta 304 sem original confirmado")
        return previous, False
    if before is None:
        output["downloaded_bytes"] += meta["size"]
    digest = _hash(part)
    if previous and previous["sha256"] == digest and previous["origin"] == item["url"]:
        part.unlink()
        original = previous
        changed = False
    else:
        try:
            original = _publish(part, db, item, digest, history)
            prior = row.get("editions", {}).get(digest)
            if prior and item["dataset"] not in KINDS:
                original.update(collected=prior.get("collected"), origin=prior["origin"])
        except FAILURES as exc:
            # Falhas de esquema detectadas antes da ingestão também preservam o recebido.
            if part.exists():
                rejected = part.parent / "quarentena" / f"{digest}.zip"
                rejected.parent.mkdir(exist_ok=True)
                part.replace(rejected)
                rejected.with_suffix(".txt").write_text(str(exc), encoding="utf-8")
                row["rejected_sha256"] = digest
            raise
        changed = True
    return {**original, "etag": meta["etag"], "modified": meta["modified"]}, changed


def sync(
    db: Path,
    *,
    preview=False,
    dataset=None,
    start=None,
    end=None,
    recheck_known=False,
    check_months=(),
    http=None,
):
    """Revalidar cada competência isoladamente. Uma falha não desfaz outro conjunto."""
    dataset = _validate(dataset, start, end)
    http = http or Http()
    if preview:
        return _plan(db, http, _load(db), dataset, start, end, recheck_known, check_months)
    folder = _store(db) / "coleta"
    with _lock(folder):
        published = {}
        state = _load(db, published=published)
        plan = _plan(db, http, state, dataset, start, end, recheck_known, check_months)
        state.update(checked_at=_now())
        output = dict(
            files=plan["files"],
            downloaded_bytes=0,
            changed=0,
            unchanged=0,
            recovered=0,
            pending=0,
            failed=0,
        )
        path = folder / "estado.json"
        _save(path, state)
        for item in plan["items"]:
            key = f"{item['month']}_{item['dataset']}"
            row = state["rows"].setdefault(key, {})
            # Preservar a última tentativa sem impedir a recuperação local da R04.
            keep = item.get("inconclusive") and not item["url"]
            if not keep:
                row.update(
                    dataset=item["dataset"],
                    month=item["month"],
                    themes=item["themes"],
                    missing=item.get("missing", False),
                    listed=bool(item["url"] and not item.get("known")),
                    last_attempt=_now(),
                )
            try:
                _reconcile_metadata(db, row)
                history = _history(row, published.get(key, {}))
                recovered = _recover(db, row, history)
                output["recovered"] += int(recovered)
                if not item["url"] and not keep:
                    row.update(
                        status="missing_file" if row["missing"] else "unavailable",
                        reason=item["reason"],
                    )
                    output["pending"] += 1
                elif item["url"]:
                    row["url"] = item["url"]
                    original, changed = _collect(
                        db, http, item, row, folder / (key + ".part"), output, history
                    )
                    output["changed" if changed or recovered else "unchanged"] += 1
                    supported = item["dataset"] in KINDS
                    row.update(
                        original=original,
                        last_success=_now(),
                        status="validated" if supported else "preserved",
                        reason=None if supported else "Validação analítica pendente",
                    )
                    row.setdefault("editions", {})[original["sha256"]] = original
            except FAILURES as exc:
                row.update(status="failed", reason=str(exc))
                output["failed"] += 1
            _save(path, state)
        return {**output, **coverage(db, dataset=dataset, start=start, end=end)}
