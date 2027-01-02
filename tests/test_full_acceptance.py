"""Aceite do perfil integral usando somente manifesto e ZIPs como entrada."""

import csv
import hashlib
import json
import os
import shutil
from collections import Counter
from dataclasses import asdict
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

import duckdb
import httpx
import pytest

from flowwatch.api import create_app
from flowwatch.catalog import query_catalog
from flowwatch.cli import main
from flowwatch.collection import coverage
from flowwatch.contracts import Query
from flowwatch.full import load_full
from flowwatch.portal import HOME
from flowwatch.report import markdown
from flowwatch.service import investigate, verify

pytestmark = [pytest.mark.real, pytest.mark.full]
BTG = "0bd0b05e-ce18-5105-bbe9-ddf16a79eff9"
NU = "926e3037-a685-553c-afa3-f7cb46ff8084"
ITAU = "9c721898-9ce0-50f1-bf85-05075557850b"
PAYMENTS = "pcm_reports_payments"


@pytest.fixture(scope="module")
def full_kit():
    if not os.getenv("FLOWWATCH_KIT_FULL"):
        pytest.skip("Defina FLOWWATCH_KIT_FULL com a raiz do kit da Sprint 02.")
    return Path(os.environ["FLOWWATCH_KIT_FULL"]).resolve(strict=True)


def control(kit, name):
    with (kit / "controle" / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.fixture(scope="module")
def full_db(full_kit, tmp_path_factory):
    workspace = tmp_path_factory.mktemp("integral")
    root = workspace / "kit"
    (root / "originais").mkdir(parents=True)
    shutil.copyfile(full_kit / "manifesto.csv", root / "manifesto.csv")
    for path in (full_kit / "originais").glob("*.zip"):
        shutil.copyfile(path, root / "originais" / path.name)
    db = workspace / "primeira.duckdb"
    with pytest.MonkeyPatch.context() as environment:
        environment.chdir(workspace)
        environment.delenv("FLOWWATCH_KIT_FULL")
        sources = load_full(root, db)
        assert len(sources) == 4
        verified = verify(db)
        assert verified["rows"] == 5_101_906 and verified["sources"] == sources
        yield db


def test_full_replay_and_independent_rebuild(full_db, full_kit):
    expected = {
        (
            r["conjunto"],
            r["mes"],
            int(r["versao"]),
            int(r["linhas"]),
            r["arquivo_zip"],
            r["sha256_zip"],
            r["sha256_csv"],
            r["origem"],
        )
        for r in control(full_kit, "particoes.csv")
    }
    root = full_db.parent / "kit"
    assert {p.name for p in root.iterdir()} == {"manifesto.csv", "originais"}
    with duckdb.connect(full_db, read_only=True) as con:
        first = query_catalog(con, "coverage", {})
    initial = verify(full_db)["sources"]
    for db in (full_db, full_db.parent / "reconstruida.duckdb"):
        sources = load_full(root, db)
        assert sources == initial
        assert len(sources) == len(expected) == 4
        assert {
            (
                s["kind"],
                s["mes"],
                s["versao"],
                s["linhas"],
                s["arquivo"],
                s["sha256"],
                s["sha256_csv"],
                s["origem"],
            )
            for s in sources
        } == expected
        assert all(s["cobertura"] == "integral" for s in sources)
        assert all(s["cliente_id"] is s["servidor_id"] is None for s in sources)
        assert verify(db)["rows"] == 5_101_906
        with duckdb.connect(db, read_only=True) as con:
            assert con.sql("SELECT count(*) FROM funil").fetchone() == (127_464,)
            assert con.sql("SELECT count(*) FROM chamadas").fetchone() == (4_974_442,)
            assert query_catalog(con, "coverage", {}) == first


def test_full_inventory_and_valid_calls(full_db, full_kit):
    expected = {
        (r["mes"], r["conjunto"], int(r["versao"]), r["grupo"]): (
            int(r["linhas"]),
            int(r["pares_distintos"]),
            int(r["chamadas_validas"]) if r["chamadas_validas"] else None,
        )
        for r in control(full_kit, "grupos.csv")
    }
    with duckdb.connect(full_db, read_only=True) as con:
        groups = query_catalog(con, "coverage", {})
        stages = query_catalog(con, "stages", {})
        volumes = query_catalog(con, "volumes", {})
    assert len(groups) == len(expected) == 16
    assert {
        (r["mes"], r["conjunto"], r["versao"], r["grupo"]): (
            r["linhas"],
            r["pares_distintos"],
            r["chamadas_validas"],
        )
        for r in groups
    } == expected
    for (month, kind, _, group), (count, _, valid) in expected.items():
        if kind == "funil":
            rows = [r for r in stages if r["mes"] == month and r["fluxo"] == group]
        else:
            rows = [r for r in volumes if r["mes"] == month and r["base"] == group]
            assert sum(r["validas"] for r in rows) == valid
        assert sum(r["linhas"] for r in rows) == count
    assert sum(r["chamadas"] for r in volumes) == 119_674_689_228
    assert sum(r["erros_cliente"] for r in volumes) == 1_788_559_226
    assert sum(r["sucessos"] for r in volumes) == 117_586_421_103
    assert sum(r["falhas"] for r in volumes) == 299_708_899


def test_network_and_each_identified_role_reconcile_independently(full_db, full_kit):
    expected = {
        (r["mes"], r["grupo"]): int(r["chamadas_validas"])
        for r in control(full_kit, "grupos.csv")
        if r["conjunto"] == "chamadas"
    }
    with duckdb.connect(full_db, read_only=True) as con:
        rows = query_catalog(con, "call-balance", {})
        assert len(rows) == 8 and all(r["status"] == "confere" for r in rows)
        assert {(r["mes"], r["base"]): r["validas"] for r in rows} == expected
        for resource in ("pair-clients", "pair-servers"):
            totals = Counter()
            for row in query_catalog(con, resource, {}):
                assert row["instituicao_id"] and row["contrapartes"] > 0
                assert "sem_par" not in row and "validas_rede" not in row
                totals[row["mes"], row["base"]] += row["validas"]
            assert totals == expected
        # Totais de rede lidos independentemente nas duas tabelas dos LEIA-ME.
        for month, network, delta in [
            ("2026-10", 59_537_744_256, 78_744_755),
            ("2026-11", 58_496_519_287, 69_388_786),
        ]:
            selected = [r for r in rows if r["mes"] == month]
            assert sum(r["validas_rede"] for r in selected) == network
            assert sum(r["sem_par"] for r in selected) == delta
            assert all(r["validas"] + r["sem_par"] == r["validas_rede"] for r in selected)
        assert [r["sem_par"] for r in query_catalog(con, "call-balance", {"base": PAYMENTS})] == [
            5_846_912,
            6_329_980,
        ]


def test_daily_failures_against_original_csv(full_db, full_kit):
    route = "/payments/v5/consents"
    path = full_kit / "originais/2026-11_chamadas-entre-instituicoes.zip"
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    assert digest == "b756c88805c6816ccb919b2563e2ac5b9a9a0dacc6b486183c36a0819813db13"
    valid, errors, days = Counter(), Counter(), Counter()
    with (
        ZipFile(path) as archive,
        TextIOWrapper(archive.open(path.stem + ".csv"), encoding="utf-8-sig") as stream,
    ):
        reader = csv.reader(line for line in stream if not line.startswith("#"))
        next(reader)
        for day, base, _, _, server, _, endpoint, outcome, error, count in reader:
            if (base, endpoint) != (PAYMENTS, route):
                continue
            valid[day, server] += 0 if error == "client" else int(count)
            if outcome == "error" and error == "server":
                errors[day, server] += int(count)
                days[day] += int(count)

    filters = dict(start="2026-11", end="2026-11", base=PAYMENTS, endpoint=route)
    with duckdb.connect(full_db, read_only=True) as con:
        rows = query_catalog(con, "daily-failures", filters)
        assert len(rows) == len(valid)
        for r in rows:
            key = r["data"], r["servidor_id"]
            assert r["validas"] == valid.pop(key) and r["falhas"] == errors[key]
            assert r["falhas_dia"] == days[r["data"]] and r["falhas_mes"] == days.total()
            assert r["sha256"] == digest and r["versao"] == 7 and r["mes_fechado"]
        day = max(days, key=days.get)
        peak = max((r for r in rows if r["data"] == day), key=lambda r: r["falhas"])
        filtered = query_catalog(con, "daily-failures", dict(filters, server=peak["servidor_id"]))
    assert filtered == [r for r in rows if r["servidor_id"] == peak["servidor_id"]]
    assert (day, peak["servidor"], peak["clientes_com_falhas"]) == (
        "2026-11-03",
        "Banco do Brasil",
        21,
    )
    assert [
        (r["validas"], r["falhas"]) for r in filtered if "2026-11-02" <= r["data"] <= "2026-11-04"
    ] == [(32_559, 150), (62_960, 16_060), (51_346, 445)]
    assert (days[day], days.total()) == (16_796, 82_952)
    assert peak["taxa_falhas"] == 16_060 / 62_960
    assert peak["participacao_dia"] == 16_060 / 16_796
    assert peak["peso_dia_no_mes"] == 16_796 / 82_952


def test_pair_activity_does_not_supply_reporting_coverage(full_db):
    period = dict(start="2026-11", end="2026-11")
    with duckdb.connect(full_db, read_only=True) as con:
        balances = query_catalog(con, "call-balance", period)
        assert sum(r["validas"] for r in balances) == 58_427_130_501
        assert sum(r["sem_par"] for r in balances) == 69_388_786
    names = ["mqd", "reporte-diario", "reporte-nota"]
    result = coverage(full_db, dataset=["chamadas-entre-instituicoes", *names], **period)
    [calls] = result["rows"]
    assert calls["validated"] and calls["indicators"] == ["volumes", "payment_calls"]
    assert result["gaps"] == [dict(dataset=name, **period, status="missing_file") for name in names]
    # Diagnóstico do kit isolado, sem consulta do catálogo remoto.
    assert result["checked_at"] is None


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


def test_directional_pairs_routes_and_partial_subset(full_db):
    with duckdb.connect(full_db, read_only=True) as con:
        totals = con.execute(
            """
            SELECT count(DISTINCT (cliente_id, servidor_id)), count(DISTINCT endpoint),
                   count(DISTINCT (cliente_id, servidor_id)) FILTER (base=?),
                   count(DISTINCT endpoint) FILTER (base=?),
                   count(*) FILTER (base=? AND cliente_id=? AND servidor_id=?),
                   count(*) FILTER (classe_de_erro='client')
            FROM chamadas
        """,
            [PAYMENTS, PAYMENTS, PAYMENTS, BTG, NU],
        ).fetchone()
        assert totals == (4075, 109, 2370, 21, 633, 890_322)
        assert len({r["endpoint"] for r in query_catalog(con, "routes", {})}) == 109
        assert len(query_catalog(con, "routes", {"base": PAYMENTS})) == 21
        assert len(query_catalog(con, "flows", {})) == 4


@pytest.mark.parametrize(
    "holder,delta,valid,success", [(NU, -6.55024148, 5536, 5529), (ITAU, 8.82777267, 2293, 2290)]
)
def test_full_payment_evidence(full_db, holder, delta, valid, success):
    result = investigate(full_db, Query(BTG, holder, "2026-10", "2026-11"))
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert result["comparisons"]["pair"]["delta_pp"] == pytest.approx(delta, abs=1e-8)
    assert result["technical"]["available"]
    assert [item["status"] for item in result["technical"]["coverage"]] == [
        "missing_file",
        "observed",
        "observed",
    ]
    october, november = result["technical"]["cohorts"]
    assert october["missing"] == [f"2026-09-{day}" for day in range(26, 31)]
    assert october["matches_funnel"] is None
    assert (november["start"], november["end"]) == ("2026-10-31", "2026-11-27")
    assert november["missing"] == []
    assert november["matches_funnel"] is True
    assert (november["valid"], november["success"], november["failures"]) == (
        valid,
        success,
        valid - success,
    )
    files = {s["arquivo"] for s in result["sources"] if s["kind"] == "chamadas"}
    assert len(files) == 2
    assert set(result["evidence"]["T"]["sources"]) == files


def test_eight_pairs_with_calls_only_in_november(full_db):
    # Determinar os pares por ID antes de abrir os pareceres, sem usar o catálogo de cobertura.
    with duckdb.connect(full_db, read_only=True) as con:
        pairs = con.execute("""
            WITH pairs AS (
                SELECT cliente_id, servidor_id FROM funil
                WHERE fluxo='pagamento' AND mes IN ('2026-10','2026-11')
                GROUP BY cliente_id, servidor_id HAVING count(DISTINCT mes)=2
            ), hits AS (
                SELECT cliente_id, servidor_id, min(data) AS first_day
                FROM chamadas WHERE base='pcm_reports_payments' AND endpoint='/payments/v5/consents'
                  AND data BETWEEN '2026-10-01' AND '2026-11-30'
                GROUP BY cliente_id, servidor_id
            )
            SELECT cliente_id, servidor_id, total FROM (SELECT *, count(*) OVER () AS total FROM pairs)
            JOIN hits USING (cliente_id, servidor_id) WHERE first_day >= DATE '2026-11-01'
        """).fetchall()
    assert len(pairs) == 8
    for client, server, total in pairs:
        assert total == 898
        result = investigate(full_db, Query(client, server, "2026-10", "2026-11"))
        september, october, november = result["technical"]["coverage"]
        assert september["status"] == "missing_file"
        assert october["status"] == "no_records" and october["observed_days"] == 0
        assert november["status"] == "observed" and november["observed_days"] > 0
        assert result["evidence"]["T"]["sources"] == [november["source"]]
        files = [s for s in result["sources"] if s["kind"] == "chamadas"]
        assert [s["arquivo"] for s in files] == [october["source"], november["source"]]
        assert [s["sha256"] for s in files] == [october["sha256"], november["sha256"]]


def test_all_payment_pairs_in_november(full_db, full_kit):
    month = "2026-11"
    with duckdb.connect(full_db, read_only=True) as con:
        rows = query_catalog(con, "reconciliation", {"start": month, "end": month})
    pairs = {(r["cliente_id"], r["servidor_id"]): r for r in rows}
    reference = control(full_kit, "reconciliacao_2026-11.csv")
    assert len(rows) == len(pairs) == len(reference) == 1121
    assert Counter(r["reconciliacao"] for r in rows) == {
        "parcial": 869,
        "confere": 70,
        "diverge": 182,
    }
    assert sum(r["dias_com_registro"] == 28 for r in rows) == 252
    volumes = Counter()
    for row in rows:
        volumes[row["reconciliacao"]] += row["etapa04a"]
    assert volumes == {"parcial": 80_508, "confere": 101_146, "diverge": 6_039_210}
    for expected in reference:
        pair = expected["cliente_id"], expected["servidor_id"]
        actual = pairs[pair]
        for field in ("iniciador", "detentor"):
            assert (actual[field] or "") == expected[field], (pair, field)
        for field in (
            "etapa01",
            "etapa02",
            "etapa04a",
            "etapa10",
            "dias_com_registro",
            "sucessos",
            "falhas",
            "validas",
        ):
            assert actual[field] == int(expected[field]), (pair, field)
        assert actual["reconciliacao"] == expected["reconciliacao"], pair


@pytest.fixture
def anyio_backend():
    return "asyncio"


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
