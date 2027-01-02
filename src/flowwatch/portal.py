"""Adaptador do formulário mensal de Arquivos publicados do Open Finance Brasil."""

import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlsplit

HOME = "https://dados.openfinancebrasil.org.br/portal-de-dados/arquivos"
MONTH = r"[0-9]{4}-(?:0[1-9]|1[0-2])"
SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"


class _Listing(HTMLParser):
    def __init__(self):
        super().__init__()
        self.months = set()
        self.selected = None
        self.in_months = False
        self.context = []
        self.entries = []
        self.open_month = False
        self.issues = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "select":
            self.in_months = a.get("name") == "mes"
        if tag == "option" and self.in_months:
            month = a.get("value") or ""
            if re.fullmatch(MONTH, month):
                self.months.add(month)
                if "selected" in a:
                    self.selected = month
        if a.get("data-mes-em-curso") == "true":
            self.open_month = True
        if tag in ("details", "li", "section", "div"):
            self.context.append((tag, a))
        group = a.get("data-conjunto")
        if group and re.fullmatch(SLUG, group):
            self.entries.append((group, self._theme(), None, None))
        if tag != "a" or not a.get("href"):
            return
        url = urljoin(HOME, a["href"])
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc != urlsplit(HOME).netloc:
            return
        if parts.path == urlsplit(HOME).path:
            for month in parse_qs(parts.query).get("mes", []):
                if re.fullmatch(MONTH, month):
                    self.months.add(month)
        if not parts.path.lower().endswith(".zip"):
            return
        name = parts.path.rsplit("/", 1)[-1]
        match = re.fullmatch(rf"({MONTH})_({SLUG})\.zip", name)
        parent = next(
            (d["data-conjunto"] for _, d in reversed(self.context) if d.get("data-conjunto")), None
        )
        if not match or (parent and parent != match[2]):
            self.issues.append(f"Nome ou conjunto de ZIP incompatível: {name}")
            return
        self.entries.append(
            (match[2], self._theme(), match[1], parts._replace(fragment="").geturl())
        )

    def _theme(self):
        return next(
            (
                a.get("data-tipo") or a.get("data-categoria")
                for _, a in reversed(self.context)
                if a.get("data-tipo") or a.get("data-categoria")
            ),
            None,
        )

    def handle_endtag(self, tag):
        if tag == "select":
            self.in_months = False
        if self.context and self.context[-1][0] == tag:
            self.context.pop()


def discover(http, *, check_months=()):
    """Consultar o seletor e meses explícitos. Nunca gerar endereços de ZIP."""
    pending = {""}
    for month in check_months:
        if not re.fullmatch(MONTH, month):
            raise ValueError("Use competências AAAA-MM.")
        pending.add(month)
    visited = set()
    entries = {}
    issues = []
    months = set()
    inconclusive = set()
    catalog_unreadable = True
    while pending:
        requested = min(pending)
        pending.remove(requested)
        visited.add(requested)
        if requested:
            inconclusive.add(requested)
        url = HOME + ("?mes=" + requested if requested else "")
        page = _Listing()
        try:
            page.feed(http.page(url))
            page.close()
        except (ValueError, OSError) as exc:
            issues.append(f"{url}: {exc}")
            continue
        issues.extend(page.issues)
        linked = {entry[2] for entry in page.entries if entry[2]}
        if not requested:
            # Uma página histórica válida não atesta a leitura do índice principal.
            catalog_unreadable = not page.entries or not (page.months or linked)
            if catalog_unreadable and page.entries:
                issues.append(f"{HOME}: nenhuma competência identificada no índice")
        if requested and page.selected and requested != page.selected:
            issues.append(f"{url}: portal devolveu {page.selected}")
            continue
        month = page.selected or requested
        if month:
            # Um seletor sem itens não substitui a consulta explícita do mesmo mês.
            if page.entries or month not in pending:
                visited.add(month)
            inconclusive.add(month)
        months.update(page.months)
        pending.update(page.months - visited)
        pending.difference_update(visited)
        if not page.entries:
            issues.append(f"{url}: catálogo vazio ou estrutura desconhecida ({month or 'índice'})")
            continue
        if requested and not page.selected and requested not in linked:
            issues.append(f"{url}: não foi possível confirmar a competência solicitada")
            continue
        inconclusive.discard(month)
        for dataset, theme, linked_month, link in page.entries:
            key = (dataset, linked_month or month)
            if not key[1]:
                continue
            months.add(key[1])
            item = entries.setdefault(
                key,
                dict(
                    dataset=dataset,
                    month=key[1],
                    themes=[],
                    url=None,
                    reason="Mês em curso" if page.open_month else "Sem link publicado",
                ),
            )
            if theme and theme not in item["themes"]:
                item["themes"].append(theme)
            if link:
                if item["url"] and item["url"] != link:
                    issues.append(f"Links distintos para {key[0]} em {key[1]}")
                else:
                    item.update(url=link, reason=None)
    if not entries and not issues:
        issues.append("Nenhuma competência identificada no catálogo")
    # O seletor anuncia meses antes de sabermos se a página deles é legível.
    readable = {month for _, month in entries} - inconclusive
    for dataset in sorted({d for d, _ in entries}):
        for month in readable:
            entries.setdefault(
                (dataset, month),
                dict(
                    dataset=dataset,
                    month=month,
                    themes=[],
                    url=None,
                    missing=True,
                    reason="Conjunto não localizado na competência",
                ),
            )
    return dict(
        catalog=HOME,
        months=sorted(months),
        confirmed_months=sorted(readable),
        inconclusive_months=sorted(inconclusive),
        catalog_unreadable=catalog_unreadable,
        issues=issues,
        items=[entries[key] for key in sorted(entries)],
    )
