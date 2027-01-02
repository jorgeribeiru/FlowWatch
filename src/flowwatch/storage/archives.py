"""Identidade, manifesto, dicionários e extração verificada dos ZIPs oficiais."""

import csv
import hashlib
import re
import zipfile
from datetime import date, datetime
from pathlib import Path

from . import COLUMNS, KINDS, TYPES
from .artifacts import STORAGE_ERRORS, file_hash

ORIGIN = "https://dados.openfinancebrasil.org.br/arquivos/"

_LABELS = {
    "Dados do cliente": "pcm_reports_clients",
    "Portabilidade de crédito": "pcm_reports_credit_portability",
    "Iniciação de pagamentos": "pcm_reports_payments",
    "Segurança": "pcm_reports_security",
}
_COUNT = r"(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)"


def network_totals(text):
    """Aceitar só a tabela identificada da edição. Não adivinhar um leiaute novo."""
    marker = "A CONTA COM AS TELAS, NESTE MÊS"
    if text.count(marker) != 1:
        return {}
    section = text.split(marker)[1].split("2. PERÍODO E VERSÃO")[0]
    lines = [" ".join(line.split()) for line in section.splitlines()]
    header = "grupo de APIs este arquivo telas diferença"
    if lines.count(header) != 1:
        return {}
    result = {}
    for line in lines[lines.index(header) + 1 :]:
        if not line:
            break
        fields = line.rsplit(" ", 3)
        if len(fields) != 4 or fields[0] not in _LABELS:
            return {}
        base = _LABELS[fields[0]]
        if base in result or not all(len(n) <= 25 and re.fullmatch(_COUNT, n) for n in fields[1:]):
            return {}
        values = tuple(int(n.replace(".", "")) for n in fields[1:])
        if any(n >= 2**63 for n in values):
            return {}
        result[base] = values
    return result


def _identity(filename: str) -> tuple[str, str]:
    match = re.fullmatch(r"([0-9]{4}-(?:0[1-9]|1[0-2]))_([a-z-]+)\.zip", filename)
    if not match or match[2] not in KINDS:
        raise ValueError(f"Arquivo inválido no manifesto: {filename}")
    return KINDS[match[2]], match[1]


def _dictionary(text, kind, month, csv_info):
    def field(label):
        matches = re.findall(rf"(?m)^[ \t]*{label}[ \t]+(\S+)", text)
        if len(matches) != 1:
            raise ValueError(f"Campo inválido no LEIA-ME: {label}")
        return matches[0]

    declared = re.findall(
        r"(?m)^[ \t]*([a-z_]+)[ \t]+(texto|data|inteiro|decimal|booleano)[ \t]+", text
    )
    types = {"DATE": "data", "INTEGER": "inteiro", "BIGINT": "inteiro"}
    expected = [(c, types.get(TYPES.get(c), "texto")) for c in COLUMNS[kind]]
    if declared != expected:
        raise ValueError("Colunas ou tipos divergentes no LEIA-ME")
    if field(re.escape(csv_info.filename)).replace(".", "") != str(csv_info.file_size):
        raise ValueError("Tamanho do CSV divergente no LEIA-ME")
    end = field("Dados até")
    measured = field("Apuração do mês")
    generated = field("Arquivo gerado em")
    version = field("Versão do arquivo")
    rows = field("Linhas")
    if (
        field("Mês de referência") != month
        or date.fromisoformat(end).isoformat() != end
        or not end.startswith(month + "-")
        or not re.fullmatch(r"[1-9][0-9]*", version)
        or not re.fullmatch(r"[1-9][0-9]*", rows)
        or not measured.endswith("Z")
        or not generated.endswith("Z")
        or datetime.fromisoformat(measured) > datetime.fromisoformat(generated)
    ):
        raise ValueError("Metadados divergentes no LEIA-ME")
    return dict(
        versao=int(version),
        linhas=int(rows),
        gerado_em=generated,
        apurado_em=measured,
        dados_ate=end,
    )


def _read_metadata(archive, filename, check_limits):
    kind, month = _identity(filename)
    stem = Path(filename).stem
    csv_name = stem + ".csv"
    expected = {csv_name, stem + ".jsonl", "LEIA-ME.txt"}
    if len(archive.infolist()) != len(expected) or set(archive.namelist()) != expected:
        raise ValueError("Membros do ZIP inválidos ou duplicados")
    csv_info = archive.getinfo(csv_name)
    check_limits(archive)
    dictionary = archive.read("LEIA-ME.txt")
    fields = _dictionary(dictionary.decode("utf-8-sig"), kind, month, csv_info)
    return fields, dictionary, csv_name


def inspect_original(path: Path, filename: str, check_limits) -> dict:
    """Monta uma linha do manifesto sem descompactar o CSV ou o JSONL."""
    try:
        with zipfile.ZipFile(path) as archive:
            fields, _, _ = _read_metadata(archive, filename, check_limits)
        return dict(
            arquivo=f"originais/{filename}",
            versao=fields["versao"],
            linhas=fields["linhas"],
            data_geracao_utc=fields["gerado_em"],
            sha256_do_zip=file_hash(path),
            origem=ORIGIN + filename,
        )
    except STORAGE_ERRORS as exc:
        raise ValueError(f"Erro ao inspecionar {filename}: {exc}") from exc


def extract(work: Path, meta: dict, check_limits):
    with zipfile.ZipFile(work / "original.zip") as archive:
        fields, dictionary, csv_name = _read_metadata(
            archive, Path(meta["arquivo"]).name, check_limits
        )
        if any(meta[key] != fields[key] for key in ("versao", "linhas", "gerado_em")):
            raise ValueError("Metadados divergentes no LEIA-ME")
        meta.update(fields)
        (work / "LEIA-ME.txt").write_bytes(dictionary)
        # Ler até o fim aciona o CRC de cada membro. Só o CSV alimenta o Silver.
        with archive.open(Path(csv_name).stem + ".jsonl") as src:
            while src.read(1024**2):
                pass
        digest = hashlib.sha256()
        with archive.open(csv_name) as src, (work / "dados.csv").open("wb") as dst:
            while chunk := src.read(1024**2):
                digest.update(chunk)
                dst.write(chunk)
        meta["sha256_csv"] = digest.hexdigest()


def manifest(root):
    seen = set()
    with (root / "manifesto.csv").open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=";", strict=True)
        if reader.fieldnames != [
            "arquivo",
            "versao",
            "linhas",
            "data_geracao_utc",
            "sha256_do_zip",
            "origem",
        ]:
            raise ValueError("Cabeçalho inválido no manifesto")
        for row in reader:
            name = row["arquivo"]
            if not name.startswith("originais/") or None in row:
                raise ValueError(f"Arquivo inválido no manifesto: {name}")
            version, rows = int(row["versao"]), int(row["linhas"])
            key = (*_identity(name.removeprefix("originais/")), version)
            if key in seen or min(version, rows) < 1:
                raise ValueError(f"Revisão repetida ou inválida: {key}")
            seen.add(key)
            yield dict(
                kind=key[0],
                mes=key[1],
                versao=version,
                linhas=rows,
                arquivo=name,
                sha256=row["sha256_do_zip"],
                origem=row["origem"],
                gerado_em=row["data_geracao_utc"],
            )
    if not seen:
        raise ValueError("Manifesto vazio")
