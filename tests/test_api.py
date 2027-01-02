import json
import os
from dataclasses import asdict
from pathlib import Path

import httpx
import pytest

from flowwatch.api import create_app
from flowwatch.catalog import RESOURCES
from flowwatch.cli import export, main
from flowwatch.contracts import Query
from flowwatch.ingest import load
from flowwatch.report import markdown
from flowwatch.service import catalog

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def client(db):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(db)), base_url="http://local"
    )


@pytest.mark.real
async def test_review_cases_match_cli_markdown_and_api(tmp_path):
    if not os.getenv("FLOWWATCH_KIT"):
        pytest.skip("Defina FLOWWATCH_KIT para os casos reais R01 e R02.")
    db = tmp_path / "review.duckdb"
    load(Path(os.environ["FLOWWATCH_KIT"]) / "entrada", db)
    cases = [
        (
            "63157678-2559-4c12-a1f8-859a278e408a",
            "a72a6d4f-79be-5362-afb6-f8d9c9c39cf5",
            500,
            "dois meses",
        ),
        (
            "18a5f8fd-836e-4a7f-8db3-32d0c98da989",
            "9415f224-9f58-56b5-af4c-085b4438e4eb",
            500,
            "mês inicial",
        ),
        (
            "0bd0b05e-ce18-5105-bbe9-ddf16a79eff9",
            "9294c0e8-ab01-5614-942d-97f261fe3454",
            500,
            "mês final",
        ),
        (
            "0bd0b05e-ce18-5105-bbe9-ddf16a79eff9",
            "926e3037-a685-553c-afa3-f7cb46ff8084",
            10000,
            None,
        ),
    ]
    async with client(db) as api:
        for initiator, holder, cutoff, zero in cases:
            q = Query(initiator, holder, "2026-10", "2026-11", cutoff)
            paths = export(db, q, tmp_path)
            payload = json.loads(Path(paths["json"]).read_text(encoding="utf8"))
            text = Path(paths["md"]).read_text(encoding="utf8")
            response = await api.get("/investigation", params=asdict(q))
            assert response.status_code == 200 and response.json() == payload
            assert markdown(response.json()) == text
            assert "estimativa é de —" not in text
            assert payload["narrative"]["hypotheses"] == []
            if zero:
                v = payload["volume"]
                assert zero in v["reason"] and v["reason"] in text
                assert payload["comparisons"]["pair"]["delta_pp"] is None
                assert v["expected"] == (0 if zero == "mês final" else None)
            else:
                assert "Nenhum detentor" in text and "[S" not in text


async def test_missing_database(tmp_path):
    path = tmp_path / "missing.duckdb"
    async with client(path) as api:
        assert (await api.get("/health")).status_code == 503
    assert not path.exists()


async def test_daily_scope_by_explicit_base(local_case, capsys):
    db, q = local_case
    async with client(db) as api:
        for base, endpoint, expected in (
            ("pcm_reports_clients", "/payments/v5/consents", "out_of_scope"),
            ("pcm_reports_payments", "/security/rota", "no_records"),
            (None, "/security/rota", "no_records"),
            ("pcm_reports_payments", "/payments/v5/consents", "observed"),
        ):
            filters = dict(start="2026-09", end=q.after, endpoint=endpoint, server=q.server)
            if base:
                filters["base"] = base
            result = catalog(db, "daily-failures", filters)
            args = [arg for k, v in filters.items() for arg in ("--" + k, v)]
            assert main(["catalog", "daily-failures", "--db", str(db), *args]) == 0
            response = await api.get("/catalog/daily-failures", params=filters)
            assert result == response.json() == json.loads(capsys.readouterr().out)
            assert [p["status"] for p in result["periods"]] == ["missing_file", expected, expected]


async def test_catalog_interfaces(local_case, capsys):
    db, q = local_case
    params = dict(start=q.after, end=q.after, client=q.client, server=q.server)
    args = ["--db", str(db), *(s for k, v in params.items() for s in ("--" + k, v))]
    async with client(db) as api:
        for resource in RESOURCES:
            if resource == "call-balance":
                assert (await api.get("/catalog/call-balance", params=params)).status_code == 422
                continue
            assert main(["catalog", resource, *args]) == 0
            cli = json.loads(capsys.readouterr().out)
            response = await api.get("/catalog/" + resource, params=params)
            assert response.status_code == 200 and response.json() == cli
            assert cli["profile"] == "demo" and cli["filters"] == params and cli["rows"]
        assert main(["catalog", "volumes", *args, "--flow", "pagamento"]) == 1
        assert "incompatíveis" in capsys.readouterr().err
        assert main(["catalog", "months", *args, "--profile", "integral"]) == 1
        assert "perfil" in capsys.readouterr().err
        for route in ("volumes?flow=pagamento", "months?extra=x", "other"):
            assert (await api.get("/catalog/" + route)).status_code == 422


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
            september, october, november = cli["technical"]["coverage"]
            assert september["status"] == "missing_file" and september["sha256"] is None
            assert (september["start"], september["end"]) == ("2026-09-26", "2026-09-30")
            assert "2026-09-26 a 2026-09-30 | Arquivo ausente" in md
            assert (october["version"], november["version"]) == (3, 7)
            if i == 0:
                assert october["status"] == november["status"] == "observed"
                assert cli["evidence"]["T"]["sources"] == [october["source"], november["source"]]
                assert "2026-09-26" in md and "0,126%" in md
                assert "não aumentou" in md
            else:
                assert october["status"] == november["status"] == "out_of_scope"
                assert october["source"] is november["source"] is None
                assert "T" not in cli["evidence"] and "[T]" not in md
                assert all(s["kind"] == "funil" for s in cli["sources"])
                assert md.count("Par fora do recorte") == 2
                assert "Sem dados técnicos" in md
                assert "0,126%" not in md and "recorte_btg_nu" not in md
