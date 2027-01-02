import json

import pytest

from flowwatch.cli import main
from flowwatch.collection import coverage
from flowwatch.portal import HOME, discover


class Site:
    def __init__(self, pages):
        self.pages = pages
        self.visits = []

    def page(self, url):
        self.visits.append(url)
        return self.pages[url]


def test_dynamic_months_deduplicated_links_and_themes():
    select = '<select name="mes"><option value="2026-12" selected>dez</option><option value="2026-11">nov</option></select>'
    link = '<a href="/arquivos/2026-11_novo-dado.zip">ZIP</a>'
    site = Site(
        {
            HOME: select + '<p data-mes-em-curso="true"></p><li data-conjunto="novo-dado"></li>',
            HOME + "?mes=2026-11": "".join(
                f'<details data-tipo="{theme}"><li data-conjunto="novo-dado">{link}</li></details>'
                for theme in ("a", "b", "a")
            ),
        }
    )
    report = discover(site)
    assert report["months"] == ["2026-11", "2026-12"]
    assert len(site.visits) == 2 and not report["issues"]
    old, current = report["items"]
    assert old["url"] == "https://dados.openfinancebrasil.org.br/arquivos/2026-11_novo-dado.zip"
    assert old["themes"] == ["a", "b"]
    assert current["url"] is None and current["reason"] == "Mês em curso"


def test_empty_changed_and_external_links_are_not_downloads():
    for html in (
        "",
        '<a href="https://other.example/2026-12_novo.zip">zip</a>',
        '<li data-conjunto="nova"><a href="/arquivos/2026-11_antiga.zip">zip</a></li>',
        '<a href="/arquivos/desconhecido.zip">zip</a>',
    ):
        result = discover(Site({HOME: html}))
        assert not result["items"] and result["issues"]


def test_wrong_selected_month_is_not_substituted():
    page = '<select name="mes"><option value="2027-01" selected></option><option value="2026-12"></option></select><li data-conjunto="x"></li>'
    report = discover(Site({HOME: page, HOME + "?mes=2026-12": page}))
    assert report["issues"] and report["inconclusive_months"] == ["2026-12"]
    assert [r["month"] for r in report["items"]] == ["2027-01"]


def test_empty_index_with_selector_does_not_consume_explicit_month():
    select = '<select name="mes"><option selected value="2026-12"></option></select>'
    site = Site({HOME: select, HOME + "?mes=2026-12": select + '<li data-conjunto="mqd"></li>'})
    result = discover(site, check_months=["2026-12"])
    assert result["catalog_unreadable"] and result["issues"]
    assert result["confirmed_months"] == ["2026-12"] and not result["inconclusive_months"]
    assert [row["dataset"] for row in result["items"]] == ["mqd"]


def test_explicit_history_uses_form_even_outside_selector(tmp_path, monkeypatch, capsys):
    current = (
        '<select name="mes"><option value="2027-01" selected></option></select>'
        '<li data-conjunto="mqd"></li>'
    )
    site = Site({HOME: current, HOME + "?mes=2026-11": current})
    monkeypatch.setattr("flowwatch.collection.Http", lambda: site)
    db = tmp_path / "history.duckdb"
    args = ["sync", "--db", str(db), "--check-month", "2026-11", "--check-month", "2027-01"]
    assert main([*args, "--preview"]) == 2
    preview = json.loads(capsys.readouterr().out)
    assert site.visits == list(site.pages)
    assert preview["months"] == ["2027-01"] and not coverage(db)["issues"]
    assert main(args) == 2
    result = json.loads(capsys.readouterr().out)
    for report in (preview, result, coverage(db, start="2026-11", end="2026-11")):
        assert report["inconclusive_months"] == ["2026-11"] and not report["gaps"]
        assert "devolveu 2027-01" in report["issues"][0]
    assert [r["month"] for r in result["rows"]] == ["2027-01"]

    site.pages[HOME + "?mes=2026-11"] = current.replace("2027-01", "2026-11")
    site.pages[HOME + "?mes=2026-12"] = current.replace("2027-01", "2026-12")
    assert main([*args, "--check-month", "2026-12"]) == 0
    recovered = json.loads(capsys.readouterr().out)
    assert not recovered["inconclusive_months"]
    assert [r["month"] for r in recovered["rows"]] == ["2026-11", "2026-12", "2027-01"]
    with pytest.raises(ValueError):
        discover(site, check_months=["2026-99"])
