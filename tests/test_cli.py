import json
from pathlib import Path

import duckdb
import pytest

from flowwatch.cli import main
from flowwatch.report import markdown
from flowwatch.service import investigate, verify


def test_missing_db(tmp_path, capsys):
    db = tmp_path / "absent.duckdb"
    assert main(["verify", "--db", str(db)]) == 1
    assert "Base ausente" in capsys.readouterr().err
    assert not db.exists()


def test_cli_roundtrip(local_case, capsys):
    db, q = local_case
    base = ["--db", str(db)]
    assert main(["load", *base, "--data-dir", str(db.parent / "entrada")]) == 0
    sources = json.loads(capsys.readouterr().out)
    assert main(["verify", *base]) == 0
    assert json.loads(capsys.readouterr().out) == {"sources": sources, "rows": 16}
    assert (
        main(
            [
                "investigate",
                *base,
                "--client",
                q.client,
                "--server",
                q.server,
                "--before",
                q.before,
                "--after",
                q.after,
                "--output-dir",
                str(db.parent),
                "--cutoff",
                "1",
            ]
        )
        == 0
    )
    paths = json.loads(capsys.readouterr().out)
    result = json.loads(Path(paths["json"]).read_text(encoding="utf-8"))
    assert result == investigate(db, q)
    text = Path(paths["md"]).read_text(encoding="utf-8")
    assert text == markdown(result)
    assert "75,00%" in text and "None" not in text
    assert result["comparisons"]["pair"]["reach_delta_pp"]["07"] is None


def test_verify_spots_corruption(local_case):
    db, _ = local_case
    with duckdb.connect(db) as con:
        con.execute("DELETE FROM historico_chamadas")
    with pytest.raises(ValueError, match="catálogo"):
        verify(db)
