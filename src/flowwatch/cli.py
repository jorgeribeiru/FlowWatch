"""Entrada local do FlowWatch."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import duckdb

from .catalog import RESOURCES
from .collection import coverage, sync
from .contracts import Query
from .full import load_full
from .portal import discover
from .report import markdown
from .service import catalog, connect, investigate, verify
from .storage.demo import load
from .storage.profiles import DATABASES, profile
from .transfer import Http

# Apenas filtros da demonstração. O motor não conhece as instituições do kit.
DEMO_CLIENT = "0bd0b05e-ce18-5105-bbe9-ddf16a79eff9"
DEMO_SERVERS = ("926e3037-a685-553c-afa3-f7cb46ff8084", "9c721898-9ce0-50f1-bf85-05075557850b")
CATALOG_FILTERS = ("client", "server", "start", "end", "flow", "base", "endpoint")


def _parser():
    parser = argparse.ArgumentParser(
        prog="flowwatch", description="Investigação local de pagamentos com redirecionamento"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("discover", help="Consultar o catálogo oficial sem baixar ZIPs")
    for name, description in [
        ("sync", "Atualizar a coleção integral pelo catálogo oficial"),
        ("coverage", "Ler a situação da coleta e os indicadores disponíveis"),
    ]:
        sub = commands.add_parser(name, help=description)
        sub.add_argument("--db", type=Path, default=DATABASES["integral"])
        sub.add_argument(
            "--dataset",
            action="append",
            help="Identificador oficial. Repita para combinar conjuntos",
        )
        sub.add_argument("--start", metavar="AAAA-MM")
        sub.add_argument("--end", metavar="AAAA-MM")
        if name == "sync":
            sub.add_argument(
                "--check-month",
                action="append",
                metavar="AAAA-MM",
                help="Consultar também este mês no formulário oficial. Repita para vários meses",
            )
            sub.add_argument(
                "--preview",
                action="store_true",
                help="Estimar bytes e espaço livre sem baixar os ZIPs",
            )
            sub.add_argument(
                "--recheck-known",
                action="store_true",
                help="Tentar também URLs oficiais já registradas que saíram do catálogo",
            )
    for name, help_text in [
        ("load", "Importar o kit externo"),
        ("verify", "Conferir catálogo e contagens"),
        ("investigate", "Gerar um parecer para o par"),
        ("demo", "Importar, validar e gerar os pareceres BTG para Nu e Itaú"),
        ("catalog", "Descobrir cobertura ou agregar dados das partições ativas"),
    ]:
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("--db", type=Path, help="Substitui o caminho padrão do perfil")
        sub.add_argument("--profile", choices=DATABASES, help="Padrão de carga: demo")
        if name in {"load", "demo"}:
            sub.add_argument(
                "--data-dir",
                type=Path,
                required=True,
                help="entrada/ no perfil demo ou raiz do kit integral",
            )
            sub.add_argument(
                "--collected-at", help="Data de coleta documentada do kit integral (AAAA-MM-DD)"
            )
        if name == "catalog":
            sub.add_argument("resource", choices=RESOURCES)
            for field in CATALOG_FILTERS:
                sub.add_argument("--" + field)
        if name in {"investigate", "demo"}:
            sub.add_argument("--cutoff", type=int, default=500)
            sub.add_argument("--output-dir", type=Path, default=Path(".local/reports"))
        if name == "investigate":
            for arg in ("client", "server", "before", "after"):
                sub.add_argument(
                    "--" + arg,
                    required=True,
                    metavar="UUID" if arg in ("client", "server") else "AAAA-MM",
                )
    return parser


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def export(db: Path, q: Query, output: Path) -> dict:
    result = investigate(db, q)
    stem = f"{q.client}_{q.server}_{q.before}_{q.after}_{q.cutoff}"
    if result["profile"] == "integral":
        stem = "integral_" + stem
    report, payload = markdown(result), _json(result)
    # Inclui os hashes e versões das fontes, os filtros e as duas representações.
    edition = hashlib.sha256((payload + report).encode("utf-8")).hexdigest()[:20]
    output.mkdir(parents=True, exist_ok=True)
    paths = {}
    for ext, content in [("json", payload), ("md", report)]:
        path = output / f"{stem}_{edition}.{ext}"
        data = content.encode("utf-8")
        try:
            with path.open("xb") as stream:
                stream.write(data)
        except FileExistsError:
            if path.read_bytes() != data:
                raise ValueError(f"Parecer divergente já existente em {path}") from None
        paths[ext] = str(path)
    return paths


def _execute(args):
    if args.command == "discover":
        return discover(Http())
    if args.command in ("sync", "coverage"):
        filters = dict(dataset=args.dataset, start=args.start, end=args.end)
        if args.command == "coverage":
            return coverage(args.db, **filters)
        return sync(
            args.db,
            preview=args.preview,
            recheck_known=args.recheck_known,
            check_months=args.check_month or (),
            **filters,
        )
    db = args.db or DATABASES[args.profile or "demo"]
    if args.command in {"demo", "load"}:
        if args.profile == "integral":
            sources = load_full(args.data_dir, db, collected_at=args.collected_at)
        elif args.collected_at is not None:
            raise ValueError("--collected-at requer --profile integral.")
        else:
            sources = load(args.data_dir, db)
        if args.command == "load":
            return sources
        result = verify(db)
        result["reports"] = [
            export(
                db,
                Query(DEMO_CLIENT, server, "2026-10", "2026-11", args.cutoff),
                args.output_dir,
            )
            for server in DEMO_SERVERS
        ]
        return result

    if args.profile:
        with connect(db) as con:
            if profile(con) != args.profile:
                raise ValueError("O perfil do banco não corresponde ao solicitado.")
    if args.command == "verify":
        return verify(db)
    if args.command == "catalog":
        return catalog(db, args.resource, {k: getattr(args, k) for k in CATALOG_FILTERS})
    q = Query(args.client, args.server, args.before, args.after, args.cutoff)
    return export(db, q, args.output_dir)


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    try:
        result = _execute(args)
        print(_json(result), end="")
        if args.command in ("discover", "sync") and (result.get("issues") or result.get("failed")):
            return 2
    except (ValueError, OSError, duckdb.Error) as exc:
        print(f"FlowWatch: {exc}", file=sys.stderr)
        return 1
    return 0
