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
