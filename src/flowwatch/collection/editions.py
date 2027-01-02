"""Publicação, histórico e recuperação das edições de uma sincronização."""

import csv
import hashlib
import re
import shutil
import tempfile
import zipfile
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

import duckdb

from .. import reporting
from ..full import check_archive_limits, inspect_original, load_full
from ..portal import MONTH
from ..storage.artifacts import file_hash, store_path

FAILURES = (
    OSError,
    ValueError,
    zipfile.BadZipFile,
    RuntimeError,
    zlib.error,
    EOFError,
    duckdb.Error,
)


_ARCHIVE_FIELDS = (
    "version",
    "dados_ate",
    "gerado_em",
    "apurado_em",
    "reference_month",
    "dictionary_sha256",
)


def read_metadata(path, item, *, versioned):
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
    if item["dataset"] in versioned and until:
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


@dataclass(frozen=True)
class Editions:
    """Usar a mesma política na recuperação local e nas novas transferências."""

    db: Path
    kinds: dict[str, str]
    versioned: set[str]
    reserve: int
    now: Callable[[], str]
    archive_metadata: Callable[[Path, dict], dict]

    def _publish(self, path, item, digest, history, *, recovery=None):
        filename = urlsplit(item["url"]).path.rsplit("/", 1)[-1]
        base = dict(sha256=digest, origin=item["url"], size=path.stat().st_size)
        if item["dataset"] in self.kinds:
            meta = inspect_original(path, filename)
            if (
                meta["origem"] != item["url"]
                or filename != f"{item['month']}_{item['dataset']}.zip"
            ):
                raise ValueError("Origem diferente da edição oficial suportada")
            if meta["sha256_do_zip"] != digest or (
                recovery and meta["versao"] != recovery["version"]
            ):
                raise ValueError("Integridade ou versão divergente no original preservado")
            known = history.get(meta["versao"])
            if known and (known["sha256"] != digest or known["origin"] != item["url"]):
                raise ValueError(
                    f"Conteúdo ou origem alterados sem mudança de versão (v{meta['versao']})"
                )
            collected_at = known.get("collected") if known else self.now()[:10]
            with zipfile.ZipFile(path) as archive:
                csv_size = archive.getinfo(Path(filename).stem + ".csv").file_size
            if (
                shutil.disk_usage(path.parent).free
                < self.reserve + path.stat().st_size + 2 * csv_size
            ):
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
                load_full(root, self.db, collected_at=collected_at)
            with duckdb.connect(self.db, read_only=True) as con:
                version, until, bronze, collected = con.execute(
                    """SELECT versao, dados_ate, bronze, coletado_em FROM revisoes_integrais
                   WHERE kind=? AND mes=? AND versao=? AND sha256=?""",
                    [self.kinds[item["dataset"]], item["month"], meta["versao"], digest],
                ).fetchone()
            return dict(**base, version=version, dados_ate=until, path=bronze, collected=collected)

        metadata = self.archive_metadata(path, item)
        number = metadata["version"]
        known = history.get(number)
        if known and known["sha256"] != digest:
            raise ValueError(f"Conteúdo alterado sem mudança de versão (v{number})")
        relative = f"coleta/originais/{digest}.zip"
        dest = store_path(self.db) / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and file_hash(dest) != digest:
            raise ValueError("Original local divergente")
        path.replace(dest)
        return dict(
            **base,
            path=relative,
            **metadata,
            collected=known.get("collected") if known else self.now()[:10],
        )

    def reconcile_metadata(self, row):
        """Completar apenas o histórico legado durante a sincronização com bloqueio."""
        if row["dataset"] not in self.versioned:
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
            path = store_path(self.db) / edition["path"]
            try:
                if (digest, path) not in checked:
                    if file_hash(path) != digest:
                        raise ValueError("SHA-256 divergente")
                    checked[digest, path] = self.archive_metadata(path, row)
                metadata = checked[digest, path]
                for field in _ARCHIVE_FIELDS:
                    if edition.get(field) is not None and edition[field] != metadata.get(field):
                        raise ValueError(f"Campo divergente no inventário: {field}")
                updates.append((edition, metadata))
            except FAILURES as exc:
                raise ValueError(
                    f"Falha na conferência do original legado {digest}: {exc}"
                ) from exc
        for edition, metadata in updates:
            edition.update(metadata)

    def history(self, row, published):
        """Cruzar todas as versões da competência, inclusive as inativas no DuckDB."""
        history = published.copy()
        if row["dataset"] not in self.kinds and row["dataset"] not in self.versioned:
            return history
        for edition in [*row.get("editions", {}).values(), row.get("original")]:
            if not edition or edition["version"] is None:
                continue
            version = edition["version"]
            known = history.get(version)
            if known and (
                known["sha256"] != edition["sha256"] or known["origin"] != edition["origin"]
            ):
                raise ValueError(f"Conflito no histórico da v{version} entre hashes ou origens")
            history[version] = {
                **edition,
                "collected": (known or {}).get("collected") or edition.get("collected"),
            }
        return history

    def recover(self, row, history):
        """Reconciliar o catálogo restaurado com as edições locais antes do HTTP."""
        if not history or row["dataset"] not in self.kinds:
            return False
        active = row.get("active")
        version = max(history)
        if active and active["version"] >= version:
            return False
        latest = history[version]
        source = store_path(self.db) / latest["path"]
        item = dict(dataset=row["dataset"], month=row["month"], url=latest["origin"])
        try:
            row["active"] = self._publish(source, item, latest["sha256"], history, recovery=latest)
        except FAILURES as exc:
            raise ValueError(f"Falha na recuperação da v{latest['version']}: {exc}") from exc
        return True

    def collect(self, http, item, row, part, output, history):
        previous = row.get("original") or row.get("active")
        if (
            previous
            and item["dataset"] not in self.kinds
            and not (store_path(self.db) / previous["path"]).is_file()
        ):
            previous = None
        etag = None
        if previous and previous["origin"] == item["url"]:
            if file_hash(store_path(self.db) / previous["path"]) != previous["sha256"]:
                raise ValueError("Integridade do original comprometida")
            probe = item.get("probe", {})
            if all(probe.get(k) in (None, previous.get(k)) for k in ("size", "etag", "modified")):
                etag = previous.get("etag")
        size = item.get("probe", {}).get("size") or 0
        if shutil.disk_usage(part.parent).free < self.reserve + size * 2:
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
        digest = file_hash(part)
        if previous and previous["sha256"] == digest and previous["origin"] == item["url"]:
            part.unlink()
            original = previous
            changed = False
        else:
            try:
                original = self._publish(part, item, digest, history)
                prior = row.get("editions", {}).get(digest)
                if prior and item["dataset"] not in self.kinds:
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
