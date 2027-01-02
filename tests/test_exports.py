from pathlib import Path

from kit import CALLS, checksums, replace

from flowwatch.cli import export
from flowwatch.ingest import load


def test_export_preserves_revisions_and_reuses_same_output(local_case):
    db, q = local_case
    output = db.parent / "reports"
    first = export(db, q, output)
    old = [Path(p).read_bytes() for p in first.values()]
    assert export(db, q, output) == first
    data = db.parent / "entrada"
    replace(data / CALLS, "success,,1", "success,,2")
    replace(
        db.parent / "fontes" / "manifesto_originais.csv",
        "2026-10_chamadas-entre-instituicoes.zip;1;",
        "2026-10_chamadas-entre-instituicoes.zip;2;",
    )
    checksums(db.parent)
    load(data, db)
    second = export(db, q, output)
    assert set(first.values()).isdisjoint(second.values())
    assert [Path(p).read_bytes() for p in first.values()] == old
    assert export(db, q, output) == second
    assert len(list(output.iterdir())) == 4
