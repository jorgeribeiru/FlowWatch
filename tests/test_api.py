import json
import os
from dataclasses import asdict
from pathlib import Path

import httpx
import pytest

from flowwatch.api import create_app
from flowwatch.cli import export, main

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def client(db):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(db)), base_url="http://local"
    )


async def test_missing_database(tmp_path):
    path = tmp_path / "missing.duckdb"
    async with client(path) as api:
        assert (await api.get("/health")).status_code == 503
    assert not path.exists()


async def test_cli_and_api_agree(local_case):
    db, query = local_case
    payload = Path(export(db, query, db.parent)["json"]).read_text(encoding="utf8")
    result = json.loads(payload)
    async with client(db) as api:
        assert (await api.get("/health")).json() == {"status": "ok", "rows": 16}
        for key in ("investigation", "ranking", "comparisons"):
            response = await api.get("/" + key, params=asdict(query))
            assert response.status_code == 200, response.text
            assert response.json() == (result if key == "investigation" else result[key])
        assert (await api.post("/investigation")).status_code == 405


async def test_invalid_filters_and_coverage(local_case):
    db, q = local_case
    async with client(db) as api:
        for change in [
            {"server": "invalid"},
            {"before": q.after},
            {"cutoff": 0},
            {"sql": "x"},
            {"after": "2026-13"},
        ]:
            r = await api.get("/investigation", params=asdict(q) | change)
            assert r.status_code == 422, r.text
        response = await api.get("/comparisons", params=asdict(q) | {"after": "2026-12"})
        assert response.status_code == 404
        assert "cobertura" in response.json()["detail"]


@pytest.mark.real
async def test_demo_parity(tmp_path, capsys):
    if not os.getenv("FLOWWATCH_KIT"):
        pytest.skip("Defina FLOWWATCH_KIT para comparar CLI e API com dados reais.")
    db = tmp_path / "api.duckdb"
    root = Path(os.environ["FLOWWATCH_KIT"])
    assert (
        main(
            [
                "demo",
                "--data-dir",
                str(root / "entrada"),
                "--db",
                str(db),
                "--output-dir",
                str(tmp_path),
            ]
        )
        == 0
    )
    reports = json.loads(capsys.readouterr().out)["reports"]
    assert len(reports) == 2
    async with client(db) as api:
        for i, files in enumerate(reports):
            cli = json.loads(Path(files["json"]).read_text(encoding="utf-8"))
            args = {k: v for k, v in cli["filters"].items() if k != "fluxo"}
            response = await api.get("/investigation", params=args)
            assert response.status_code == 200
            assert response.json() == cli
            md = Path(files["md"]).read_text(encoding="utf-8")
            assert cli["technical"]["available"] == (i == 0)
            if i == 0:
                assert "2026-09-26" in md and "0,126%" in md
                assert "não aumentou" in md
            else:
                assert "Sem dados técnicos" in md
                assert "0,126%" not in md and "recorte_btg_nu" not in md
