"""Cobertura, pareceres e paridade entre CLI e API no perfil integral."""

import json
import shutil
from dataclasses import asdict
from pathlib import Path

import httpx
import pytest
from support.integral import BTG, ITAU, NU, PAYMENTS

from flowwatch.api import create_app
from flowwatch.cli import main
from flowwatch.collection import coverage
from flowwatch.contracts import Query
from flowwatch.full import load_full
from flowwatch.portal import HOME
from flowwatch.report import markdown
from flowwatch.service import investigate, verify

pytestmark = [pytest.mark.real, pytest.mark.full]


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_partial_index_preserves_kit_without_new_attempt(
    full_kit, tmp_path, monkeypatch, capsys
):
    class HistoricalOnly:
        def page(self, url):
            if url == HOME:
                raise OSError("HTTP 503")
            assert url == HOME + "?mes=2026-12"
            return (
                '<select name="mes"><option selected value="2026-12"></option></select>'
                '<li data-conjunto="mqd"></li>'
            )

    db = tmp_path / "partial.duckdb"
    load_full(full_kit, db, collected_at="2026-12-26")
    before = coverage(db)
    monkeypatch.setattr("flowwatch.collection.Http", HistoricalOnly)
    args = ["sync", "--db", str(db), "--check-month", "2026-12"]
    assert main([*args, "--preview"]) == 2
    preview = json.loads(capsys.readouterr().out)
    assert preview["catalog_unreadable"] and coverage(db) == before
    assert main(args) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["pending"] == 1 and result["files"] == result["failed"] == 0
    assert result["rows"][:4] == before["rows"]
    assert result["rows"][4]["dataset"] == "mqd"
    saved = coverage(db)
    assert saved["rows"] == result["rows"] and saved["catalog_unreadable"]
    assert main(["coverage", "--db", str(db)]) == 0
    assert json.loads(capsys.readouterr().out) == saved
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(db)), base_url="http://local"
    ) as api:
        assert (await api.get("/coverage")).json() == saved
    assert verify(db)["rows"] == 5_101_906


@pytest.mark.anyio
async def test_unfiltered_coverage_finds_missing_november_calls(full_kit, tmp_path, capsys):
    db = tmp_path / "partial.duckdb"
    root = tmp_path / "kit"
    (root / "originais").mkdir(parents=True)
    lines = (full_kit / "manifesto.csv").read_bytes().splitlines(keepends=True)
    (root / "manifesto.csv").write_bytes(
        b"".join(line for line in lines if b"2026-11_chamadas" not in line)
    )
    for file in (full_kit / "originais").glob("*.zip"):
        if not file.name.startswith("2026-11_chamadas"):
            shutil.copyfile(file, root / "originais" / file.name)
    load_full(root, db)
    assert verify(db)["rows"] == 2_673_617
    period = dict(start="2026-10", end="2026-11")
    calls = "chamadas-entre-instituicoes"
    filtered = coverage(db, dataset=calls, **period)
    general = coverage(db, **period)
    assert general["issues"] == filtered["issues"] and len(general["issues"]) == 1
    assert calls in general["issues"][0] and "2026-11" in general["issues"][0]
    assert len(general["rows"]) == 3
    assert (
        coverage(db)["gaps"]
        == general["gaps"]
        == [dict(dataset=calls, start="2026-11", end="2026-11", status="missing_file")]
    )
    assert not coverage(db, dataset="funil-de-conversao", **period)["issues"]
    assert (
        main(["coverage", "--db", str(db), "--start", period["start"], "--end", period["end"]]) == 0
    )
    assert json.loads(capsys.readouterr().out) == general
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(db)), base_url="http://local"
    ) as api:
        assert (await api.get("/coverage", params=period)).json() == general
    result = investigate(db, Query(BTG, NU, period["start"], period["end"]))
    assert [item["status"] for item in result["technical"]["coverage"]] == [
        "missing_file",
        "observed",
        "missing_file",
    ]


@pytest.mark.anyio
async def test_belvo_dock_missing_vs_unobserved(full_kit, tmp_path, capsys):
    q = Query(
        "5883e379-43b1-4184-8304-df32a018620e",
        "b20c07c6-ec63-5add-bdef-e1023017f166",
        "2026-10",
        "2026-11",
    )
    db = tmp_path / "belvo.duckdb"
    root = tmp_path / "kit"
    shutil.copytree(full_kit / "originais", root / "originais")
    lines = (full_kit / "manifesto.csv").read_bytes().splitlines(keepends=True)
    subset = [line for line in lines if b"2026-10_chamadas" not in line]
    flags = [s for k, v in asdict(q).items() for s in ("--" + k, str(v))]
    reports = []
    transport = httpx.ASGITransport(app=create_app(db))
    async with httpx.AsyncClient(transport=transport, base_url="http://local") as api:
        for name, rows in [("sem-outubro", subset), ("com-outubro", lines)]:
            (root / "manifesto.csv").write_bytes(b"".join(rows))
            assert len(load_full(root, db)) == len(rows) - 1
            out = tmp_path / name
            args = ["investigate", "--db", str(db), "--output-dir", str(out), *flags]
            assert main(args) == 0
            paths = json.loads(capsys.readouterr().out)
            result = json.loads(Path(paths["json"]).read_text(encoding="utf-8"))
            md = Path(paths["md"]).read_text(encoding="utf-8")
            response = await api.get("/investigation", params=asdict(q))
            assert response.status_code == 200 and response.json() == result
            assert markdown(response.json()) == md
            assert result["technical"]["daily"] == [
                dict(date="2026-11-22", valid=8, success=8, failures=0)
            ]
            reports.append((result, md))

    (absent, first), (present, second) = reports
    assert absent != present, "O parecer omitiu a carga de outubro sem observações"
    assert absent["technical"]["coverage"][1]["status"] == "missing_file"
    assert present["technical"]["coverage"][1]["status"] == "no_records"
    assert "2026-10-01 a 2026-10-31 | Arquivo ausente" in first
    assert "2026-10-01 a 2026-10-31 | Sem registros do par na rota" in second
    assert absent["evidence"] == present["evidence"]
    assert absent["comparisons"] == present["comparisons"]
    assert absent["technical"]["cohorts"] == present["technical"]["cohorts"]
    assert present["technical"]["civil"][0]["valid"] is None
    assert present["evidence"]["T"]["sources"] == [
        "originais/2026-11_chamadas-entre-instituicoes.zip"
    ]
    october = next(
        s for s in present["sources"] if s["kind"] == "chamadas" and s["mes"] == q.before
    )
    assert october["versao"] == 3 and october["sha256"] in second
    assert october["arquivo"] not in first and october["arquivo"] in second


@pytest.mark.anyio
async def test_full_cli_and_api(full_db, tmp_path, capsys):
    args = ["--db", str(full_db), "--profile", "integral"]
    transport = httpx.ASGITransport(app=create_app(full_db))
    async with httpx.AsyncClient(transport=transport, base_url="http://local") as api:
        for resource, params in [
            ("coverage", {}),
            ("call-balance", {}),
            ("pair-clients", dict(base=PAYMENTS, client=BTG)),
            ("pair-servers", dict(base=PAYMENTS, server=NU)),
            (
                "daily-failures",
                dict(base=PAYMENTS, endpoint="/payments/v5/consents", start="2026-11"),
            ),
            ("reconciliation", dict(start="2026-11", end="2026-11")),
        ]:
            flags = [s for k, v in params.items() for s in ("--" + k, v)]
            assert main(["catalog", resource, *args, *flags]) == 0
            cli = json.loads(capsys.readouterr().out)
            response = await api.get("/catalog/" + resource, params=params)
            assert response.status_code == 200 and cli == response.json()
            assert cli["profile"] == "integral"
        for holder in (NU, ITAU):
            query = asdict(Query(BTG, holder, "2026-10", "2026-11"))
            flags = [s for k, v in query.items() for s in ("--" + k, str(v))]
            assert main(["investigate", *args, *flags, "--output-dir", str(tmp_path)]) == 0
            paths = json.loads(capsys.readouterr().out)
            result = json.loads(Path(paths["json"]).read_text(encoding="utf-8"))
            response = await api.get("/investigation", params=query)
            assert response.status_code == 200 and response.json() == result
            assert result["profile"] == "integral"
            md = Path(paths["md"]).read_text(encoding="utf-8")
            assert markdown(response.json()) == md
            assert "/payments/v5/consents" in md and "recorte de chamadas é parcial" not in md
