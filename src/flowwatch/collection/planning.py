"""Conciliação do catálogo com o histórico e estimativa de espaço para os downloads."""

import shutil

from ..portal import discover
from .diagnostics import _diagnose, _inconclusive, _selected


def _merge_catalog(found, state, dataset, recheck_known):
    """Incluir as edições locais sem atribuir um link conhecido à descoberta atual."""
    for field in ("issues", "confirmed_months", "inconclusive_months", "catalog_unreadable"):
        state[field] = found[field]
    readable = set(found["confirmed_months"])
    items = {f"{r['month']}_{r['dataset']}": r for r in found.pop("items")}
    if items and not dataset:
        names = {r["dataset"] for r in items.values()}
        if state["catalog_unreadable"]:
            names.update(state.get("catalog_datasets", []))
        state["catalog_datasets"] = sorted(names)
    for key, old in state["rows"].items():
        inconclusive = _inconclusive(state, old["month"])
        item = items.setdefault(
            key,
            dict(
                dataset=old["dataset"],
                month=old["month"],
                themes=old["themes"],
                url=None,
                missing=old.get("missing", False) or old["month"] in readable,
                inconclusive=inconclusive,
                reason="Consulta inconclusiva" if inconclusive else "Ausente do catálogo atual",
            ),
        )
        known = old.get("url") or old.get("active", {}).get("origin")
        if old.get("active") or old.get("original"):
            item.pop("missing", None)
        if not item["url"] and recheck_known and known:
            item.update(url=known, known=True)
    return items


def _plan(db, http, state, dataset, start, end, recheck_known, check_months):
    found = discover(http, check_months=check_months)
    items = _merge_catalog(found, state, dataset, recheck_known)
    sizes = []
    scope = []
    for _, item in sorted(items.items()):
        if not _selected(item, dataset, start, end):
            continue
        scope.append(item)
        if item["url"]:
            try:
                item["probe"] = http.probe(item["url"])
            except (ValueError, OSError) as exc:
                # Nem todo servidor admite HEAD. A tentativa GET continua independente.
                item["probe_error"] = str(exc)
            sizes.append(item.get("probe", {}).get("size"))
    parent = db.resolve().parent
    while not parent.exists():
        parent = parent.parent
    return dict(
        **found,
        items=scope,
        files=len(sizes),
        unknown_sizes=sizes.count(None),
        known_bytes=sum(size or 0 for size in sizes),
        free_bytes=shutil.disk_usage(parent).free,
    ) | _diagnose(state, items.values(), dataset, start, end)
