"""R02. Contagens nulas, taxas indefinidas e o cenário de referência."""

import duckdb
import pytest

from flowwatch.report import markdown
from flowwatch.service import investigate


@pytest.mark.parametrize(
    ("zero_before", "zero_after", "when"),
    [
        (True, False, "mês inicial"),
        (False, True, "mês final"),
        (True, True, "dois meses"),
    ],
)
def test_zero_base_scenarios(local_case, zero_before, zero_after, when):
    db, q = local_case
    with duckdb.connect(db) as con:
        for month, zero in ((q.before, zero_before), (q.after, zero_after)):
            if zero:
                con.execute("UPDATE historico_funil SET requisicoes=0 WHERE mes=?", [month])
    result = investigate(db, q)
    pair = result["comparisons"]["pair"]
    assert pair["delta_pp"] is None and pair["relative_change"] is None
    a, b = pair["periods"]
    assert a["rate"] == (None if zero_before else 0.75)
    assert b["rate"] == (None if zero_after else 0.75)
    v = result["volume"]
    assert v["duration"] == pytest.approx(-a["y"] / 5)
    if zero_before:
        assert v["expected"] is v["difference"] is v["conversion"] is v["intensity"] is None
    else:
        assert v["expected"] == v["difference"] == v["conversion"] == 0
        assert v["intensity"] == pytest.approx(-2.4)
    assert when in v["reason"]
    assert not result["narrative"]["hypotheses"]
    text = markdown(result)
    assert v["reason"] in text and "separa os efeitos" not in text
    assert "—" not in text.split("## Cenário do par")[1].split("## Chamadas")[0]
    assert "efeito de taxa de —" not in text.lower()


def test_measured_zero_rate_still_supports_estimate(local_case):
    db, q = local_case
    with duckdb.connect(db) as con:
        con.execute(
            "UPDATE historico_funil SET requisicoes=0 WHERE etapa='10' AND mes=?", [q.before]
        )
    r = investigate(db, q)
    assert r["volume"]["expected"] == 0
    assert r["volume"]["difference"] == 3
    assert r["volume"]["reason"] is None
    assert "estimativa é de 0,00" in markdown(r)
