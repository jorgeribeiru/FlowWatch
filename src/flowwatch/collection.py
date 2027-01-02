"""Inventário local e sincronização sequencial das edições públicas."""

import csv
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
import zipfile
import zlib
from calendar import monthrange
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import urlsplit

import duckdb

from . import reporting, resilience
from .analysis import _calendar
from .full import (
    _hash,
    check_archive_limits,
    has_payment_data,
    inspect_original,
    load_full,
    verify_artifacts,
)
from .ingest import KINDS, sources
from .portal import MONTH, SLUG, discover
from .profiles import profile
from .transfer import Http

DATASETS = {kind: name for name, kind in KINDS.items()}
INSTITUTIONAL = {"chamadas-de-apis", "consentimentos"}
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


def _store(db):
    return Path(str(db.resolve()) + ".files")


@contextmanager
def _lock(folder):
    """O sistema libera o bloqueio também quando o coletor termina abruptamente."""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "sync.lock").open("a+b") as file:
        file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("Já existe uma sincronização em andamento para este banco.") from exc
        yield


def _save(path, state):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    # Leitores externos no Windows podem bloquear uma troca atômica por instantes.
    for delay in (0.05, 0.15, 0.3):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            time.sleep(delay)
    tmp.replace(path)


def _load(db, *, published=None):
    path = _store(db) / "coleta" / "estado.json"
    state = (
        json.loads(path.read_text(encoding="utf-8")) if path.exists() else dict(rows={}, issues=[])
    )
    # Estados anteriores à R04 guardavam a data somente na fotografia da fonte ativa.
    # Aproveitar a data documentada sem assumir que a edição continua publicada.
    for row in state["rows"].values():
        cached = row.pop("active", None)
        if cached and cached.get("collected"):
            for edition in [*row.get("editions", {}).values(), row.get("original")]:
                if edition and edition["sha256"] == cached["sha256"]:
                    edition.setdefault("collected", cached["collected"])
    if db.is_file():
        with duckdb.connect(db, read_only=True) as con:
            current = profile(con)
            if current is None:
                # O rollback da primeira carga pode deixar um DuckDB sem tabelas.
                return state
            if current != "integral":
                raise ValueError("A coleta exige banco integral.")
            if published is not None:
                verify_artifacts(con, db)
                for kind, month, version, digest, origin, collected in con.sql("""
                    SELECT kind, mes, versao, sha256, origem, coletado_em
                    FROM revisoes_integrais
                """).fetchall():
                    key = f"{month}_{DATASETS[kind]}"
                    published.setdefault(key, {})[version] = dict(
                        sha256=digest, origin=origin, collected=collected
                    )
            payments = {}
            if con.sql(
                "SELECT 1 FROM information_schema.tables WHERE table_name='indicadores_revisao'"
            ).fetchone():
                payments = dict(
                    con.sql("""
                        SELECT sha256, pagamento FROM indicadores_revisao
                        JOIN fontes_ativas USING (kind, mes, versao, sha256)
                    """).fetchall()
                )
            for s in sources(con):
                dataset = DATASETS[s["kind"]]
                key = f"{s['mes']}_{dataset}"
                row = state["rows"].setdefault(
                    key,
                    dict(
                        dataset=dataset, month=s["mes"], themes=[], status="validated", reason=None
                    ),
                )
                payment = payments.get(s["sha256"])
                if payment is None:
                    payment = has_payment_data(con, s["kind"], _store(db) / s["parquet"])
                row["active"] = dict(
                    payment=payment,
                    version=s["versao"],
                    dados_ate=s["dados_ate"],
                    sha256=s["sha256"],
                    size=s["bytes"],
                    origin=s["origem"],
                    path=s["bronze"],
                    collected=s["coletado_em"],
                )
    return state


def _methodology(dataset, month, until):
    """Calendário da metodologia pública, independente da existência de medições."""
    if dataset == "consentimentos":
        _, _, start, last = _calendar(month)
        return dict(
            grain=["day", "institution", "role"],
            aggregation="snapshot",
            window_start=start.isoformat(),
            window_end=last.isoformat(),
            partial=until < last.isoformat() if until else None,
        )
    _, last, _, _ = _calendar(month)
    return dict(
        grain=["day", "base", "institution", "role", "endpoint", "method", "http_status"],
        aggregation="sum_single_role",
        window_start=month + "-01",
        window_end=last.isoformat(),
        partial=until < last.isoformat() if until else None,
    )


def _inconclusive(state, month):
    return month in state.get("inconclusive_months", ()) or (
        state.get("catalog_unreadable", False) and month not in state.get("confirmed_months", ())
    )


def coverage(db: Path, *, dataset=None, start=None, end=None):
    """Fotografia da coleta e edição analítica efetivamente selecionada no DuckDB."""
    dataset = _validate(dataset, start, end)
    state = _load(db)
    result = []
    for _, row in sorted(state["rows"].items()):
        if not _selected(row, dataset, start, end):
            continue
        active = row.get("active") if db.is_file() else None
        edition = active or row.get("original") or {}
        until = edition.get("dados_ate")
        if row["dataset"] in INSTITUTIONAL:
            row["methodology"] = _methodology(row["dataset"], row["month"], until)
        metrics = []
        if active:
            if row["dataset"] == "funil-de-conversao":
                metrics = ["stages"]
                if active["payment"] and _closed(until):
                    metrics.append("payment_conversion")
            else:
                metrics = ["volumes"]
                if active["payment"]:
                    metrics.append("payment_calls")
        preserved = bool(edition) and (_store(db) / edition["path"]).is_file()
        for original in row.get("editions", {}).values():
            original["preserved"] = (_store(db) / original["path"]).is_file()
        if row["status"] == "preserved" and not preserved:
            row.update(status="failed", reason="Original local ausente")
        name = row["dataset"]
        if name in resilience.RESILIENCE or name in reporting.REPORTING:
            family = reporting if name in reporting.REPORTING else resilience
            row["methodology"] = family.methodology(name, row["month"], until)
            row["next_step"] = resilience.next_step(row, _inconclusive(state, row["month"]))
            if name in reporting.REPORTING:
                row["next_step"] += " " + reporting.REPORTING[name]
        result.append(
            {
                **row,
                "scope": "integral",
                "validated": bool(active),
                "preserved": preserved,
                "version": edition.get("version"),
                "dados_ate": until,
                "last_success": row.get("last_success") or edition.get("collected"),
                "last_attempt": row.get("last_attempt"),
                "indicators": metrics,
            }
        )
    return dict(
        profile="integral",
        checked_at=state.get("checked_at"),
        rows=result,
        **_diagnose(state, state["rows"].values(), dataset, start, end),
    )


def _ordinal(month):
    return int(month[:4]) * 12 + int(month[5:]) - 1


def _label(n):
    return f"{n // 12:04d}-{n % 12 + 1:02d}"


def _diagnose(state, inventory, dataset, start, end):
    """Comparar cada conjunto com a mesma janela sem fabricar linhas de dados."""
    unknown = set(state.get("inconclusive_months", []))
    result = dict(
        issues=list(state["issues"]),
        gaps=[],
        confirmed_months=state.get("confirmed_months", []),
        inconclusive_months=sorted(unknown),
        catalog_unreadable=state.get("catalog_unreadable", False),
    )
    if start or end:
        requested = dataset[0] if len(dataset) == 1 else list(dataset) or None
        result["requested"] = dict(dataset=requested, start=start, end=end)
    names = dataset or (state.get("catalog_datasets", []) if start or end else ())
    months = {name: set() for name in names}
    missing = {}
    bounds = set()
    for row in inventory:
        month = row["month"]
        if dataset and row["dataset"] not in dataset:
            continue
        bounds.add(month)
        available = months.setdefault(row["dataset"], set())
        if not row.get("missing") or row.get("active") or row.get("original"):
            available.add(month)
        elif month not in unknown:
            missing.setdefault(row["dataset"], set()).add(month)
    first = start or min(bounds, default=None)
    last = end or max(bounds, default=None)
    if result["catalog_unreadable"]:
        # Sem o próprio índice, só há evidência para o intervalo do acervo local.
        if not bounds:
            return result
        first, last = max(first, min(bounds)), min(last, max(bounds))
        if first > last:
            return result
    elif (not first or not last or first > last) and any(
        (not start or m >= start) and (not end or m <= end) for m in unknown
    ):
        return result
    if not months and (start or end):
        months[None] = set()
    for name, present in sorted(months.items()):
        if result["catalog_unreadable"] and result["confirmed_months"]:
            # Não estender o acervo até uma página histórica isolada. Ausências
            # identificadas nas páginas lidas continuam registradas por conjunto.
            ranges = []
            for month in sorted(missing.get(name, ())):
                if first <= month <= last:
                    if ranges and _ordinal(ranges[-1][1]) + 1 == _ordinal(month):
                        ranges[-1] = (ranges[-1][0], month)
                    else:
                        ranges.append((month, month))
        elif not first or not last or first > last:
            ranges = [(start, end)]
        else:
            ranges = []
            cursor = _ordinal(first)
            # Uma consulta inconclusiva interrompe a lacuna sem indicar observação.
            excluded = sorted(_ordinal(m) for m in present | unknown if first <= m <= last)
            for month in [*excluded, _ordinal(last) + 1]:
                if cursor < month:
                    ranges.append((_label(cursor), _label(month - 1)))
                cursor = month + 1
        for left, right in ranges:
            result["gaps"].append(dict(dataset=name, start=left, end=right, status="missing_file"))
            result["issues"].append(
                f"Sem registro no inventário para {name or 'todos os conjuntos'} "
                f"de {left or 'início'} a {right or 'fim'}."
            )
    return result


def _closed(until):
    if not until:
        return False
    day = date.fromisoformat(until)
    return day.day == monthrange(day.year, day.month)[1]


def _validate(dataset, start, end):
    names = (dataset,) if isinstance(dataset, str) else dataset or ()
    if any(not isinstance(name, str) or not re.fullmatch(SLUG, name) for name in names):
        raise ValueError("Identificador de conjunto inválido.")
    for month in (start, end):
        if month is not None and not re.fullmatch(MONTH, month):
            raise ValueError("Use competências AAAA-MM.")
    if start and end and start > end:
        raise ValueError("Período invertido.")
    return tuple(dict.fromkeys(names))


def _selected(row, dataset, start, end):
    return (
        (not dataset or row["dataset"] in dataset)
        and (not start or row["month"] >= start)
        and (not end or row["month"] <= end)
    )


def _plan(db, http, state, dataset, start, end, recheck_known, check_months):
    found = discover(http, check_months=check_months)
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
