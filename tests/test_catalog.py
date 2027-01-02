"""Consultas, fronteiras da coorte e ausência de cobertura em um kit mínimo."""

import duckdb
import pytest
from support.archives import CALL, manifest, package

from flowwatch.catalog import RESOURCES, query_catalog
from flowwatch.full import load_full
from flowwatch.service import catalog

NOVEMBER = {"start": "2026-11", "end": "2026-11"}
PAYMENTS = "pcm_reports_payments"
CONSENTS = "/payments/v5/consents"


def test_daily_failures_separate_denominators_and_revisions(tmp_path):
    db = tmp_path / "daily.duckdb"
    server = "00000000-0000-4000-8000-000000000002"
    client = "00000000-0000-4000-8000-000000000001"
    call = CALL.replace("001,", client + ",").replace(",002,", f",{server},")
    error = call.replace("success,,0", "error,server,2")
    rows = [
        call[:-1] + "6",
        error,
        error,
        error.replace(client, "003").replace(server, "004"),
        error.replace("/rota", "/outra"),
        error.replace("pcm_reports_payments", "pcm_reports_security"),
        error.replace("10-31", "10-30"),
        call.replace("10-31", "10-29").replace("success,,0", "error,client,20"),
        call.replace("10-31", "10-28")[:-1] + "3",
    ]
    filters = dict(server=server, base=PAYMENTS, endpoint="/rota")
    for version in (1, 2):
        manifest(tmp_path, package(tmp_path, rows, version=version))
        [source] = load_full(tmp_path, db)
        result = catalog(db, "daily-failures", filters)
        assert load_full(tmp_path, db) == [source]
        assert catalog(db, "daily-failures", filters) == result
        good, zero, previous, current = result["rows"]
        assert good["taxa_falhas"] == 0 and good["participacao_dia"] is None
        assert zero["validas"] == 0 and zero["erros_cliente"] == 20
        assert zero["taxa_falhas"] is zero["participacao_dia"] is None
        assert previous["falhas_dia"] == 2 and previous["participacao_dia"] == 1
        assert current["versao"] == version and current["sha256"] == source["sha256"]
        assert current["falhas"] == 4 and current["validas"] == 10
        assert current["taxa_falhas"] == 0.4 and current["clientes_com_falhas"] == 1
        assert current["falhas_dia"] == 6 and current["participacao_dia"] == 4 / 6
        assert current["falhas_mes"] == 8 and current["peso_dia_no_mes"] == 6 / 8
        selected = catalog(db, "daily-failures", dict(filters, client=client))["rows"]
        assert selected[-1]["falhas_dia"] == 4 and selected[-1]["falhas_mes"] == 6
        rows.append(call.replace("10-31", "10-28")[:-1] + "1")

    with duckdb.connect(db) as con:
        con.sql("UPDATE revisoes_integrais SET dados_ate='2026-10-30' WHERE versao=2")
        partial = query_catalog(con, "daily-failures", filters)[0]
        assert partial["mes_fechado"] is False and partial["taxa_falhas"] == 0
        assert partial["falhas_mes"] is partial["peso_dia_no_mes"] is None


def test_daily_failures_empty_base_in_integral_is_in_scope(tmp_path):
    db = tmp_path / "full.duckdb"
    manifest(tmp_path, package(tmp_path, [CALL]))
    load_full(tmp_path, db)
    result = catalog(db, "daily-failures", {"base": "pcm_reports_security"})
    assert not result["rows"] and result["periods"][0]["status"] == "no_records"


def test_daily_failures_partial_scope_and_absence(local_case):
    db, q = local_case
    result = catalog(db, "daily-failures", dict(start="2026-09", end=q.after))
    assert [r["status"] for r in result["periods"]] == ["missing_file", "observed", "observed"]
    assert all(r["falhas_mes"] is r["participacao_dia"] is None for r in result["rows"])
    for filters, status in [
        ({"server": q.client}, "out_of_scope"),
        ({"endpoint": "/z"}, "no_records"),
    ]:
        empty = catalog(db, "daily-failures", dict(NOVEMBER, **filters))
        assert not empty["rows"] and empty["periods"][0]["status"] == status


def test_network_follows_revision_and_never_distributes_unknown_calls(tmp_path):
    db = tmp_path / "balance.duckdb"
    header = "A CONTA COM AS TELAS, NESTE MÊS\n  grupo de APIs     este arquivo  telas  diferença\n"
    rows = [
        CALL[:-1] + "1",
        CALL[:-1] + "1",
        CALL.replace(",002,", ",003,").replace("success,,0", "error,client,9"),
    ]
    for version, line, status, difference in [
        (1, "2 1.002 1.000", "confere", 1000),
        (2, "3 1.003 1.000", "diverge", None),
        (3, "2 100 20", "diverge", None),
        (4, "2 2x 0", "sem_referencia", None),
        (5, "2 2 0", "confere", 0),
    ]:
        text = header + "Iniciação de pagamentos  " + line + "\n\n"
        manifest(tmp_path, package(tmp_path, rows, version=version, summary=text))
        [source] = load_full(tmp_path, db)
        with duckdb.connect(db, read_only=True) as con:
            [balance] = query_catalog(con, "call-balance", {})
            assert balance["sha256"] == source["sha256"] and balance["versao"] == version
            assert (balance["status"], balance["sem_par"]) == (status, difference)
            [client] = query_catalog(con, "pair-clients", {})
            assert (client["validas"], client["chamadas"], client["contrapartes"]) == (2, 11, 2)
            servers = query_catalog(con, "pair-servers", {})
            assert [(s["instituicao_id"], s["validas"]) for s in servers] == [
                ("002", 2),
                ("003", 0),
            ]
    with duckdb.connect(db) as con:
        con.sql("UPDATE revisoes_integrais SET dados_ate='2026-10-15' WHERE versao=5")
        [partial] = query_catalog(con, "call-balance", {})
        assert partial["status"] == "mes_incompleto" and partial["sem_par"] is None


def test_discovery_preserves_roles_and_separates_sources(local_case):
    db, q = local_case
    filters = dict(NOVEMBER, client=q.client, server=q.server)
    with duckdb.connect(db, read_only=True) as con:
        assert query_catalog(con, "months", filters) == [
            {"mes": q.after, "conjunto": "chamadas"},
            {"mes": q.after, "conjunto": "funil"},
        ]
        assert query_catalog(con, "flows", filters) == [{"fluxo": "pagamento"}]
        assert query_catalog(con, "routes", filters) == [{"base": PAYMENTS, "endpoint": CONSENTS}]
        assert query_catalog(con, "institutions", dict(filters, flow="pagamento")) == [
            {"instituicao_id": q.client, "nome": None, "papel": "cliente", "conjunto": "funil"},
            {"instituicao_id": q.server, "nome": "B", "papel": "servidor", "conjunto": "funil"},
        ]
        rows = query_catalog(con, "coverage", dict(filters, endpoint=CONSENTS))
        assert rows == [
            {
                "mes": q.after,
                "conjunto": "chamadas",
                "versao": 1,
                "grupo": PAYMENTS,
                "linhas": 2,
                "pares_distintos": 1,
                "chamadas_validas": 2,
                "cobertura": "parcial",
            }
        ]
        for resource in RESOURCES:
            if resource == "call-balance":
                with pytest.raises(ValueError, match="rede"):
                    query_catalog(con, resource, filters)
                continue
            assert query_catalog(con, resource, dict(filters, server=q.client)) == []
        assert query_catalog(con, "volumes", {"endpoint": "/' OR true --"}) == []
        assert query_catalog(con, "coverage", {"base": "pcm_reports_security"}) == []
        [balance] = query_catalog(con, "call-balance", NOVEMBER)
        assert balance["status"] == "recorte_parcial"
        assert balance["validas"] == 2 and balance["sem_par"] is balance["validas_rede"] is None


def test_stages_and_volumes_keep_zeroes_multiplicity_and_error_classes(local_case):
    db, q = local_case
    with duckdb.connect(db) as con:
        con.execute("UPDATE historico_funil SET requisicoes=0 WHERE etapa='04a'")
        stages = query_catalog(con, "stages", dict(NOVEMBER, flow="pagamento"))
        assert {r["etapa"]: r["requisicoes"] for r in stages} == {
            "01": 4,
            "04a": 0,
            "05": 2,
            "06": 4,
            "09a": 1,
            "10": 3,
        }
        con.execute("""
            INSERT INTO historico_chamadas
            SELECT data, base, cliente_id, cliente, servidor_id, servidor, endpoint,
                   'error', classe, n, versao
            FROM (SELECT * FROM historico_chamadas WHERE data='2026-11-01' LIMIT 1)
            CROSS JOIN (VALUES ('client', 7), ('server', 3)) AS extra(classe, n)
        """)
        assert query_catalog(con, "volumes", {"start": q.after, "base": PAYMENTS}) == [
            {
                "mes": q.after,
                "base": PAYMENTS,
                "endpoint": CONSENTS,
                "linhas": 4,
                "chamadas": 12,
                "sucessos": 2,
                "falhas": 3,
                "erros_cliente": 7,
                "validas": 5,
            }
        ]
        october, november = query_catalog(con, "coverage", {"base": PAYMENTS})
        assert (october["chamadas_validas"], november["chamadas_validas"]) == (2, 5)


def test_reconciliation_distinguishes_missing_zero_and_extra_calls(local_case):
    db, q = local_case
    with duckdb.connect(db) as con:

        def cohort():
            [row] = query_catalog(con, "reconciliation", dict(NOVEMBER, client=q.client))
            return row

        con.execute("UPDATE historico_chamadas SET endpoint='/payments/v5/consents/other'")
        absent = cohort()
        assert absent["reconciliacao"] == "sem_registro"
        assert absent["dias_com_registro"] == 0
        assert absent["sucessos"] is absent["falhas"] is absent["validas"] is None
        con.execute("""
            INSERT INTO historico_chamadas
            SELECT d, base, cliente_id, cliente, servidor_id, servidor, '/payments/v5/consents',
                   'error', 'client', 1, versao
            FROM (SELECT * FROM historico_chamadas LIMIT 1)
            CROSS JOIN generate_series(DATE '2026-11-01', DATE '2026-11-27', INTERVAL 1 DAY) AS t(d)
        """)
        partial = cohort()
        assert partial["reconciliacao"] == "parcial"
        assert (partial["dias_com_registro"], partial["validas"]) == (27, 0)
        con.execute("""
            INSERT INTO historico_chamadas
            SELECT d, base, cliente_id, cliente, servidor_id, servidor, '/payments/v5/consents',
                   resultado, classe, 2, versao
            FROM (SELECT * FROM historico_chamadas LIMIT 1)
            CROSS JOIN (VALUES ('2026-10-31', 'success', NULL), ('2026-10-31', 'error', 'server'),
                               ('2026-11-28', 'success', NULL)) AS t(d, resultado, classe)
        """)
        assert cohort()["reconciliacao"] == "sem_etapas"
        con.execute("""
            INSERT INTO historico_funil
            SELECT * REPLACE ('02' AS etapa, 2 AS requisicoes)
            FROM historico_funil WHERE etapa='01' AND mes='2026-11'
        """)
        complete = cohort()
        assert complete["reconciliacao"] == "confere"
        assert complete["dias_com_registro"] == complete["dias_esperados"] == 28
        assert (complete["inicio"], complete["fim"]) == ("2026-10-31", "2026-11-27")
        assert (complete["sucessos"], complete["falhas"], complete["validas"]) == (2, 2, 4)
        con.execute("UPDATE historico_funil SET requisicoes=1 WHERE etapa='02'")
        assert cohort()["reconciliacao"] == "diverge"


@pytest.mark.parametrize(
    "resource,filters",
    [
        ("unknown", {}),
        ("call-balance", {"endpoint": CONSENTS}),
        ("call-balance", {"flow": "pagamento"}),
        ("pair-servers", {"flow": "pagamento"}),
        ("daily-failures", {"flow": "pagamento"}),
        ("daily-failures", {"method": "POST"}),
        ("months", {"period": "2026-10"}),
        ("months", {"client": "a"}),
        ("coverage", {"start": "2026-13"}),
        ("months", {"start": "2026-11", "end": "2026-10"}),
        ("flows", {"flow": "outro"}),
        ("stages", {"base": PAYMENTS}),
        ("volumes", {"flow": "pagamento"}),
        ("routes", {"base": "OUTRA"}),
        ("routes", {"endpoint": "consents"}),
        ("institutions", {"flow": "pagamento", "endpoint": CONSENTS}),
        ("reconciliation", {}),
        ("reconciliation", dict(NOVEMBER, start="2026-10")),
        ("reconciliation", dict(NOVEMBER, base="pcm_reports_clients")),
        ("reconciliation", dict(NOVEMBER, endpoint="/outra")),
    ],
)
def test_reject_invalid_filters_before_query(resource, filters):
    with duckdb.connect() as con, pytest.raises(ValueError):
        query_catalog(con, resource, filters)
