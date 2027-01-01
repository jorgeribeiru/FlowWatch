"""R01. Só observações comparáveis devem dar origem a hipóteses."""

from dataclasses import replace

import duckdb

from flowwatch.report import markdown
from flowwatch.service import investigate


def test_cutoff_excludes_all_without_changing_the_parameter(local_case):
    db, q = local_case
    r = investigate(db, replace(q, cutoff=5))
    assert r["filters"]["cutoff"] == r["ranking"]["cutoff"] == 5
    assert r["stages"] == []
    assert "S" not in r["evidence"]
    assert not r["narrative"]["hypotheses"]
    text = markdown(r)
    assert "Nenhum detentor" in text and "reduzir o corte" in text
    assert "[S" not in text and "Entre os 0" not in text
    assert "Demais agrupados" in text


def test_stable_is_distinct_from_missing(local_case):
    db, q = local_case
    stable = investigate(db, q)
    assert stable["stages"][0]["05"] == 0
    assert not stable["narrative"]["hypotheses"]
    assert "permaneceu estável" in markdown(stable)
    with duckdb.connect(db) as con:
        con.execute(
            "DELETE FROM historico_funil WHERE etapa IN ('05','06','07') AND mes=?", [q.after]
        )
    missing = investigate(db, q)
    assert missing["stages"][0]["05"] is None
    assert "S" not in missing["evidence"]
    assert "sem dados comparáveis" in markdown(missing)
    assert not missing["narrative"]["hypotheses"]


def test_one_change_does_not_imply_a_shared_pattern(local_case):
    db, q = local_case
    with duckdb.connect(db) as con:
        con.execute(
            "UPDATE historico_funil SET requisicoes=1 WHERE etapa IN ('05','06') AND mes=?",
            [q.after],
        )
    result = investigate(db, q)
    assert result["stages"][0]["05"] < 0
    assert result["comparisons"]["without_server"]["periods"][0]["n"] is None
    assert "S" in result["evidence"]
    assert not result["narrative"]["hypotheses"]
    assert "evidência suficiente" in markdown(result)
