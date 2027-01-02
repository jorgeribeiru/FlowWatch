"""Sincronização sequencial das edições públicas e consulta da cobertura local."""

from datetime import UTC, datetime
from pathlib import Path

from .. import reporting, resilience
from ..storage import KINDS
from ..storage.artifacts import store_path
from ..transfer import Http
from .diagnostics import INSTITUTIONAL, _validate, coverage
from .editions import FAILURES, Editions, read_metadata
from .inventory import _load, _lock, _save
from .inventory import time as time
from .planning import _plan

VERSIONED = INSTITUTIONAL | resilience.RESILIENCE | reporting.REPORTING.keys()
RESERVE = 512 * 1024**2


def _now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def _archive_metadata(path, item):
    return read_metadata(path, item, versioned=VERSIONED)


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
    editions = Editions(
        db=db,
        kinds=KINDS,
        versioned=VERSIONED,
        reserve=RESERVE,
        now=_now,
        archive_metadata=_archive_metadata,
    )
    folder = store_path(db) / "coleta"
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
                editions.reconcile_metadata(row)
                history = editions.history(row, published.get(key, {}))
                recovered = editions.recover(row, history)
                output["recovered"] += int(recovered)
                if not item["url"] and not keep:
                    row.update(
                        status="missing_file" if row["missing"] else "unavailable",
                        reason=item["reason"],
                    )
                    output["pending"] += 1
                elif item["url"]:
                    row["url"] = item["url"]
                    original, changed = editions.collect(
                        http, item, row, folder / (key + ".part"), output, history
                    )
                    output["changed" if changed or recovered else "unchanged"] += 1
                    supported = item["dataset"] in editions.kinds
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
