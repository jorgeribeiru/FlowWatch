"""Entrada local do FlowWatch."""

import argparse
import json
import sys
from pathlib import Path

import duckdb

from .contracts import Query
from .ingest import load
from .report import markdown
from .service import investigate, verify

DEFAULT_DB = Path(".local/flowwatch.duckdb")
# Apenas filtros da demonstração. O motor não conhece as instituições do kit.
DEMO_CLIENT = "0bd0b05e-ce18-5105-bbe9-ddf16a79eff9"
DEMO_SERVERS = ("926e3037-a685-553c-afa3-f7cb46ff8084", "9c721898-9ce0-50f1-bf85-05075557850b")


def _parser():
    parser = argparse.ArgumentParser(
        prog="flowwatch", description="Investigação local de pagamentos com redirecionamento"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in [
        ("load", "Importar o kit externo"),
        ("verify", "Conferir catálogo e contagens"),
        ("investigate", "Gerar um parecer para o par"),
        ("demo", "Importar, validar e gerar os dois pareceres da Sprint 01"),
    ]:
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("--db", type=Path, default=DEFAULT_DB)
        if name in {"load", "demo"}:
            sub.add_argument("--data-dir", type=Path, required=True)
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
    report, payload = markdown(result), _json(result)
    output.mkdir(parents=True, exist_ok=True)
    paths = {}
    for ext, content in [("json", payload), ("md", report)]:
        path = output / f"{stem}.{ext}"
        path.write_text(content, encoding="utf-8", newline="\n")
        paths[ext] = str(path)
    return paths


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    db = args.db
    try:
        if args.command == "load":
            result = load(args.data_dir, db)
        elif args.command == "verify":
            result = verify(db)
        elif args.command == "investigate":
            q = Query(args.client, args.server, args.before, args.after, args.cutoff)
            result = export(db, q, args.output_dir)
        else:
            load(args.data_dir, db)
            result = verify(db)
            result["reports"] = [
                export(
                    db,
                    Query(DEMO_CLIENT, server, "2026-10", "2026-11", args.cutoff),
                    args.output_dir,
                )
                for server in DEMO_SERVERS
            ]
        print(_json(result), end="")
    except (ValueError, OSError, duckdb.Error) as exc:
        print(f"FlowWatch: {exc}", file=sys.stderr)
        return 1
    return 0
