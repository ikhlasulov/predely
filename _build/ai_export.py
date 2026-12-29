# -*- coding: utf-8 -*-
"""Экспорт машиночитаемых версий сайта и SEO-разметки.

Модуль читает уже собранные HTML-страницы (исходник book.tex не нужен)
и создаёт слой, ориентированный на ИИ-агентов и поисковые системы:

- ``llms.txt``            — карта сайта для ИИ (конвенция llmstxt.org);
- ``llms-full.txt``       — полный текст книги одним файлом;
- ``articles/*.md``, ``terms/*.md``, ``*.md`` — Markdown-зеркала всех
  страниц: тот же URL с расширением ``.md``;
- ``ai/index.json``       — структурная карта сайта с метаданными;
- ``ai/theses.json``      — все 3624 тезиса с якорями вида ``#p3-s2``;
- ``ai/graph.json``       — граф перекрёстных ссылок;
- ``ai/bibliography.json``— библиография (425 записей);
- ``ai/quotes.json``      — аяты и хадисы с указанием разделов;
- ``robots.txt``          — доступ для ИИ-краулеров;
- ``sitemap.xml``         — карта для поисковых систем.

Дополнительно в каждую HTML-страницу инъектируются SEO-теги (canonical,
Open Graph, Twitter Card, JSON-LD, ``link rel=alternate`` на Markdown).
Инъекция идемпотентна: повторный запуск ничего не дублирует.

Запуск вручную::

    python3 -m _build.ai_export

Основная сборка (``python3 -m _build.build``) вызывает этот модуль
автоматически в конце.
"""

from __future__ import annotations

import json
import re
import sys
from html import unescape as html_unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

from . import config

OUT = Path(__file__).resolve().parent.parent
AI_DIR = OUT / "ai"

# --------------------------------------------------------------------------- #
# Базовые помощники
# --------------------------------------------------------------------------- #


def abs_url(rel: str) -> str:
    """Абсолютный URL для пути относительно корня сайта."""
    rel = (rel or "").strip().replace("\\", "/").lstrip("/")
    if rel.startswith("http://") or rel.startswith("https://"):
        return rel
    return config.SITE_URL + rel


def abs_link(href: str, page: str) -> str:
    """Абсолютный URL для href, найденного на странице (page — путь от корня сайта)."""
    href = (href or "").strip()
    if not href or href.startswith(("http://", "https://", "mailto:")):
        return href
    return urljoin(config.SITE_URL + page, href)


def _norm_space(s: str) -> str:
    return re.sub(r"\s+", " ", s)


def _strip_tags(fragment: str) -> str:
    return _norm_space(html_unescape(re.sub(r"<[^>]+>", "", fragment))).strip()


def _attr(attrs, name: str) -> str:
    for k, v in attrs:
        if k == name:
            return v or ""
    return ""


def extract_main(html_text: str) -> str:
    m = re.search(r"<main[^>]*>(.*?)</main>", html_text, re.S)
    return m.group(1) if m else ""


def meta_description(html_text: str) -> str:
    m = re.search(
        r'<meta\s+name="description"\s+content="([^"]*)"', html_text, re.I
    )
    if m:
        return html_unescape(m.group(1)).strip()
    m = re.search(
        r'<meta\s+content="([^"]*)"\s+name="description"', html_text, re.I
    )
    return html_unescape(m.group(1)).strip() if m else ""


def page_title(html_text: str) -> str:
    m = re.search(r"<title>(.*?)</title>", html_text, re.S)
    raw = html_unescape(m.group(1)).strip() if m else ""
    # «Метод и термины — Пределы обоснования» → «Метод и термины»
    for sep in (" — Пределы обоснования", " | Пределы обоснования"):
        if raw.endswith(sep):
            raw = raw[: -len(sep)]
    return raw.strip()


# --------------------------------------------------------------------------- #
# Конвертер HTML → Markdown
# --------------------------------------------------------------------------- #

SKIP_TAGS = {"script", "style", "form", "label", "input", "button",
             "svg", "template", "select", "option", "nav"}

# Пустые (void) элементы из SKIP_TAGS: закрывающего тега нет,
# содержимого не имеют — режим пропуска для них не включается.
VOID_SKIP_TAGS = {"input"}

INLINE_TAGS = {"span", "a", "em", "i", "strong", "b", "sup", "sub",
               "code", "small", "cite", "abbr", "mark"}


class MarkdownConverter(HTMLParser):
    """Конвертер фрагмента HTML статьи в Markdown.

    Рассчитан на разметку, которую генерирует ``_build/pages.py``:
    абзацы ``p.prose`` с тезисами ``span.thesis``, списки ``ul.book-list``,
    цитаты ``figure.quote-block``, теоремы, формулы ``div.equation``
    (юникодная математика), таблицы ``table.wikitable``.
    """

    def __init__(self, markers: bool = True, base: str = ""):
        super().__init__(convert_charrefs=True)
        self.markers = markers
        self.base = base or config.SITE_URL
        self.out: list[str] = []
        self.list_stack: list[dict] = []
        self.captures: list[dict] = []  # стек буферов: link | cell | quote | equation
        self.skip_depth = 0
        self.table: dict | None = None
        self.row: list[str] | None = None

    # -- служебное ---------------------------------------------------------- #

    def _emit(self, text: str) -> None:
        if self.captures:
            self.captures[-1]["parts"].append(text)
        else:
            self.out.append(text)

    def _raw(self, text: str) -> None:
        """Вывод без capture-перехвата (для структурных маркеров)."""
        if self.captures and self.captures[-1]["kind"] in ("cell", "link"):
            self.captures[-1]["parts"].append(text)
        else:
            self.out.append(text)

    # -- текст -------------------------------------------------------------- #

    def handle_data(self, data: str) -> None:
        if self.skip_depth or not data:
            return
        if self.captures and self.captures[-1]["kind"] == "quote":
            text = _norm_space(data)
        else:
            text = _norm_space(data)
        if text:
            self._emit(text)

    def handle_entityref(self, name: str) -> None:  # запасной вариант
        self._emit(html_unescape(f"&{name};"))

    def handle_starttag(self, tag, attrs) -> None:
        cls = _attr(attrs, "class") or ""
        id_ = _attr(attrs, "id")
        href = _attr(attrs, "href")

        if tag in SKIP_TAGS:
            if tag not in VOID_SKIP_TAGS:
                self.skip_depth += 1
            return
        if self.skip_depth:
            return

        if tag == "a":
            self.captures.append({"kind": "link", "href": href, "parts": []})
            return
        if tag in ("th", "td") and self.table is not None:
            self.captures.append({"kind": "cell", "parts": []})
            return
        if tag == "blockquote":
            self.captures.append({"kind": "quote", "parts": []})
            return
        if tag == "div" and "equation" in cls.split() and "equation-math" not in cls.split():
            self.captures.append({"kind": "equation", "parts": [], "depth": 0})
            if id_:
                self._raw(f"\n\n<!--{id_}-->")
            return
        if tag == "div" and self.captures and self.captures[-1]["kind"] == "equation":
            self.captures[-1]["depth"] += 1
            return

        if tag in ("em", "i"):
            self._emit("*")
        elif tag in ("strong", "b"):
            self._emit("**")
        elif tag == "sup":
            self._emit("<sup>")
        elif tag == "sub":
            self._emit("<sub>")
        elif tag == "br":
            self._raw("\n")
        elif tag in ("h1", "h2", "h3", "h4", "h5"):
            level = int(tag[1])
            self._raw("\n\n" + "#" * level + " ")
        elif tag == "p":
            self._raw("\n\n")
            if self.markers and id_:
                self._raw(f"<!--{id_}-->\n\n")
        elif tag in ("ul", "ol"):
            self.list_stack.append({"tag": tag, "n": 0})
            self._raw("\n")
        elif tag == "li":
            if self.list_stack:
                ctx = self.list_stack[-1]
                ctx["n"] += 1
                indent = "  " * (len(self.list_stack) - 1)
                bullet = "-" if ctx["tag"] == "ul" else f"{ctx['n']}."
                self._raw("\n" + indent + bullet + " ")
                if self.markers and id_:
                    self._raw(f"<!--{id_}--> ")
        elif tag == "table":
            self.table = {"rows": []}
            self._raw("\n\n")
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag == "figure":
            self._raw("\n\n")
        elif tag == "article":
            self._raw("\n\n")
        elif tag == "hr":
            self._raw("\n\n---\n\n")
        elif tag == "img":
            src = _attr(attrs, "src") or ""
            alt = _attr(attrs, "alt") or ""
            if src:
                self._emit(f"![{alt}]({abs_url(src)})")
        # прочие контейнеры (div, section, span, figure...) — прозрачны

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIP_TAGS:
            if self.skip_depth:
                self.skip_depth -= 1
            return
        if self.skip_depth:
            return

        if tag == "a" and self.captures and self.captures[-1]["kind"] == "link":
            cap = self.captures.pop()
            text = _norm_space("".join(cap["parts"])).strip()
            href = cap["href"]
            if not text:
                return
            if href and not href.startswith("#"):
                target = href if href.startswith(("http://", "https://", "mailto:")) \
                    else urljoin(self.base, href)
                self._emit(f"[{text}]({target})")
            else:
                self._emit(text)
            return
        if tag in ("th", "td") and self.captures and self.captures[-1]["kind"] == "cell":
            cap = self.captures.pop()
            cell = _norm_space("".join(cap["parts"])).strip()
            if self.row is not None:
                self.row.append(cell)
            return
        if tag == "tr" and self.table is not None:
            if self.row is not None:
                self.table["rows"].append(self.row)
                self.row = None
            return
        if tag == "table" and self.table is not None:
            rows = self.table["rows"]
            self.table = None
            if rows:
                ncol = max(len(r) for r in rows)
                for r in rows:
                    r.extend([""] * (ncol - len(r)))
                header, body = rows[0], rows[1:]
                md = ["| " + " | ".join(header) + " |",
                      "|" + "|".join([" --- "] * ncol) + "|"]
                for r in body:
                    md.append("| " + " | ".join(r) + " |")
                self._raw("\n".join(md) + "\n\n")
            return
        if tag == "blockquote" and self.captures and self.captures[-1]["kind"] == "quote":
            cap = self.captures.pop()
            text = _norm_space("".join(cap["parts"])).strip()
            if text:
                self._raw("\n\n> " + text + "\n\n")
            return
        if tag == "div" and self.captures and self.captures[-1]["kind"] == "equation":
            cap = self.captures[-1]
            if cap.get("depth", 0) > 0:
                cap["depth"] -= 1
                return
            self.captures.pop()
            text = _norm_space("".join(cap["parts"])).strip()
            # Отделяем номер формулы: «T⊢φ,(1)» → «T⊢φ, (1)"
            text = re.sub(r"([^\s])\((\d+)\)$", r"\1 (\2)", text)
            if text:
                self._raw("\n\n" + text + "\n\n")
            return

        if tag in ("em", "i"):
            self._emit("*")
        elif tag in ("strong", "b"):
            self._emit("**")
        elif tag == "sup":
            self._emit("</sup>")
        elif tag == "sub":
            self._emit("</sub>")
        elif tag in ("h1", "h2", "h3", "h4", "h5"):
            self._raw("\n\n")
        elif tag == "p":
            self._raw("\n\n")
        elif tag == "li":
            self._raw("\n")
        elif tag in ("ul", "ol"):
            if self.list_stack:
                self.list_stack.pop()
            self._raw("\n\n")

    # -- сборка ------------------------------------------------------------ #

    def result(self) -> str:
        text = "".join(self.out)
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"(?m)^\s+", "", text)
        return text.strip()


def html_to_md(fragment: str, markers: bool = True, base: str = "") -> str:
    conv = MarkdownConverter(markers=markers, base=base)
    conv.feed(fragment)
    conv.close()
    return conv.result()


# --------------------------------------------------------------------------- #
# Разбор страниц
# --------------------------------------------------------------------------- #


def load_site_index() -> dict:
    raw = (OUT / "assets" / "titles.js").read_text(encoding="utf-8")
    i = raw.find("{")
    data, _ = json.JSONDecoder().raw_decode(raw[i:])
    return data


def load_search_data() -> dict:
    raw = (OUT / "assets" / "search-data.js").read_text(encoding="utf-8")
    i = raw.find("{")
    data, _ = json.JSONDecoder().raw_decode(raw[i:])
    return data


def parse_article(path: Path) -> dict:
    h = path.read_text(encoding="utf-8")
    name = path.name
    m = re.match(r"(\d+)-", name)
    num = m.group(1) if m else ""

    title = page_title(h)
    desc = meta_description(h)

    body_m = re.search(
        r'<div id="text" class="article-text">(.*?)</div>\s*(?=<section class="article-section")',
        h, re.S,
    )
    body_html = body_m.group(1) if body_m else ""

    # Источники статьи (секция id="sources")
    src_m = re.search(
        r'<section class="article-section" id="sources">(.*?)</section>', h, re.S)
    sources_list = []
    if src_m:
        for li in re.findall(r"<li[^>]*>(.*?)</li>", src_m.group(1), re.S):
            num_m = re.search(r"\[(\d+)\]", li)
            # Убираем номер и ссылку «в литературе» из текста записи
            text = re.sub(r'<span class="bib-number">[^<]*</span>', '', li)
            text = re.sub(r'<a class="source-link"[^>]*>[^<]*</a>', '', text)
            sources_list.append({
                "num": int(num_m.group(1)) if num_m else None,
                "text": _strip_tags(text).strip(" ."),
            })

    # Сведения (инфобокс)
    def info(field: str) -> str:
        mm = re.search(
            rf"<th>{field}</th><td>(.*?)</td>", h, re.S)
        return _strip_tags(mm.group(1)) if mm else ""

    part = info("Часть")
    volume = info("Объём")
    n_theses = info("Тезисов")
    n_quotes = info("Цитат")
    n_sources = info("Источников")
    cats_html = re.search(r"<th>Категории</th><td>(.*?)</td>", h, re.S)
    categories = re.findall(r">([^<>]+)</a>", cats_html.group(1)) if cats_html else []

    # Ссылки «см. также»
    see = re.search(
        r'<section class="article-section" id="see-also">(.*?)</section>', h, re.S)
    xrefs: list[str] = []
    backrefs: list[str] = []
    terms_out: list[str] = []
    page_rel = "articles/" + name
    if see:
        for h3_block in see.group(1).split("<h3>")[1:]:
            head = h3_block.split("</h3>")[0]
            links = [
                abs_link(x, page_rel)
                for x in re.findall(r'<a href="([^"]+)"', h3_block)
            ]
            if head.startswith("В этой статье есть ссылки"):
                xrefs.extend(links)
            elif head.startswith("На эту статью ссылаются"):
                backrefs.extend(links)
    key_terms_m = re.search(
        r'<section class="article-section" id="key-terms">(.*?)</section>', h, re.S)
    if key_terms_m:
        for href, _label in re.findall(r'<a href="([^"]+)">([^<]+)</a>', key_terms_m.group(1)):
            terms_out.append(abs_link(href, page_rel))

    prev_url = next_url = ""
    pm = re.search(r'<a class="prev" href="([^"]+)"', h)
    nm = re.search(r'<a class="next" href="([^"]+)"', h)
    if pm:
        prev_url = abs_link(pm.group(1), page_rel)
    if nm:
        next_url = abs_link(nm.group(1), page_rel)

    # Тезисы из поискового индекса
    theses = _article_theses(path.name)

    return {
        "kind": "article",
        "num": num,
        "num_int": int(num) if num.isdigit() else 0,
        "title": title,
        "url": abs_url("articles/" + name),
        "md": abs_url("articles/" + name.replace(".html", ".md")),
        "path": path,
        "group": part,
        "categories": categories,
        "volume": volume,
        "n_theses": n_theses,
        "n_quotes": n_quotes,
        "n_sources": n_sources,
        "summary": desc,
        "body_html": body_html,
        "sources_list": sources_list,
        "xrefs": xrefs,
        "backrefs": backrefs,
        "terms": terms_out,
        "prev": prev_url,
        "next": next_url,
        "theses": theses,
    }


_THESIS_CACHE: dict[str, list[dict]] = {}
_ALL_THESES: list[dict] | None = None


def _all_thesis_records() -> list[dict]:
    """Все тезисные записи поискового индекса (статьи + приложения)."""
    global _ALL_THESES
    if _ALL_THESES is None:
        data = load_search_data()
        _ALL_THESES = [
            rec for rec in data.get("records", [])
            if rec.get("type") == "thesis"
        ]
    return _ALL_THESES


def _plural(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def _article_theses(html_name: str) -> list[dict]:
    """Тезисы статьи из поискового индекса (assets/search-data.js)."""
    if not _THESIS_CACHE:
        data = load_search_data()
        for rec in data.get("records", []):
            if rec.get("type") != "thesis":
                continue
            url = rec.get("url", "")
            key = url.split("#")[0]
            _THESIS_CACHE.setdefault(key, []).append(rec)
    return _THESIS_CACHE.get("articles/" + html_name, [])


def parse_term(path: Path) -> dict:
    h = path.read_text(encoding="utf-8")
    title = page_title(h)
    name = path.name
    page_rel = "terms/" + name

    def section(sid: str) -> str:
        m = re.search(
            rf'<section class="article-section" id="{sid}">(.*?)</section>', h, re.S)
        return m.group(1) if m else ""

    definition = ""
    source = ""
    m = re.search(r'<div class="definition"><p>(.*?)</p>', h, re.S)
    if m:
        definition = _strip_tags(m.group(1))
    sm = re.search(r'<div class="definition-source">.*?<a href="([^"]+)">(.*?)</a>', h, re.S)
    if sm:
        source = abs_link(sm.group(1), page_rel)

    occurrences = []
    for li in re.findall(r"<li>(.*?)</li>", section("occurrences"), re.S):
        link = re.search(r'<a href="([^"]+)">(.*?)</a>', li)
        excerpt = re.search(r'<div class="occurrence-excerpt">(.*?)</div>', li, re.S)
        if link:
            occurrences.append({
                "url": abs_link(link.group(1), page_rel),
                "article": _strip_tags(link.group(2)),
                "excerpt": _strip_tags(excerpt.group(1)) if excerpt else "",
            })

    related = []
    for href, label in re.findall(r'<a href="([^"]+)">([^<]*)</a>', section("related")):
        related.append({"title": label.strip(), "url": abs_link(href, page_rel)})

    return {
        "kind": "term",
        "title": title,
        "slug": name.replace(".html", ""),
        "url": abs_url("terms/" + name),
        "md": abs_url("terms/" + name.replace(".html", ".md")),
        "path": path,
        "definition": definition,
        "source": source,
        "occurrences": occurrences,
        "related": related,
    }


def parse_page(path: Path) -> dict:
    h = path.read_text(encoding="utf-8")
    has_md = path.name not in ("search.html", "404.html")
    return {
        "kind": "page",
        "title": page_title(h),
        "url": abs_url(path.name),
        "md": abs_url(path.name.replace(".html", ".md")) if has_md else "",
        "path": path,
        "summary": meta_description(h),
        "main_html": extract_main(h),
    }


# --------------------------------------------------------------------------- #
# Генерация Markdown-зеркал
# --------------------------------------------------------------------------- #

ANCHOR_NOTE = (
    "Якоря: `#p3-s2` = абзац 3, тезис 2 · `#q1` = цитата 1 · "
    "`#eq-1` = формула 1 · `#list1-4` = пункт списка · "
    "`#src-66` = источник · `#b-129` = запись литературы"
)


def article_markdown(a: dict) -> str:
    lines = [
        f"# Раздел {a['num_int']}. {a['title']}",
        "",
        f"> Энциклопедия «Пределы обоснования» · Раздел {a['num_int']} из 76 · "
        f"Часть: {a['group']}",
        f"> Объём: {a['volume']} · Тезисов: {a['n_theses']} · "
        f"Цитат: {a['n_quotes']} · Источников: {a['n_sources']}",
        f"> Категории: {', '.join(a['categories'])}",
        f"> HTML: {a['url']} · PDF: {abs_url('predely-obosnovaniya.pdf')}",
        f"> {ANCHOR_NOTE}",
        "",
    ]
    body = html_to_md(a["body_html"], markers=True, base=a["url"])
    if body:
        lines.append(body)
        lines.append("")

    if a["xrefs"]:
        lines.append("## См. также")
        lines.append("")
        lines.append("**Ссылки из этой статьи:** " + ", ".join(a["xrefs"]))
        lines.append("")
    if a["backrefs"]:
        lines.append("**Ссылки на эту статью:** " + ", ".join(a["backrefs"]))
        lines.append("")
    if a["terms"]:
        links = [u for u in a["terms"]]
        lines.append("**Ключевые понятия:** " + ", ".join(links))
        lines.append("")

    if a.get("sources_list"):
        lines.append("## Источники")
        lines.append("")
        for s in a["sources_list"]:
            label = f"[{s['num']}] " if s["num"] else ""
            lines.append(f"- {label}{s['text']}")
        lines.append("")

    nav = []
    if a["prev"]:
        nav.append(f"← Предыдущий: {a['prev']}")
    if a["next"]:
        nav.append(f"Следующий: {a['next']} →")
    if nav:
        lines.append("---")
        lines.append("")
        lines.append(" · ".join(nav))
        lines.append("")
    return "\n".join(lines)


def term_markdown(t: dict) -> str:
    lines = [
        f"# {t['title']}",
        "",
        "> Термин исследования · словарная статья энциклопедии «Пределы обоснования»",
        "",
        "## Значение",
        "",
        t["definition"],
        "",
    ]
    if t["source"]:
        lines += [f"Источник определения: {t['source']}", ""]
    if t["occurrences"]:
        lines += ["## Упоминания в тексте", ""]
        for o in t["occurrences"]:
            ex = o["excerpt"]
            if not (ex.startswith("«") or ex.startswith('"')):
                ex = f"«{ex}»"
            lines.append(f"- {o['url']} — {ex}")
        lines.append("")
    if t["related"]:
        links = [f"[{r['title']}]({r['url']})" for r in t["related"]]
        lines += ["## Связанные термины", "", ", ".join(links), ""]
    return "\n".join(lines)


def _prepare_main(p: dict) -> str:
    """Очистка основного содержимого страницы перед конвертацией."""
    main = re.sub(r'<header class="page-header">.*?</header>', '',
                  p["main_html"], flags=re.S)
    main = main.replace('<div class="contents-meta">', '<div class="note-dash">— ')
    main = main.replace('<div class="bib-backlinks">', '<span> · </span>')
    main = re.sub(r'<span class="badge[^"]*">([^<]*)</span>', r'\1 · ', main)
    # Счётчики главной: «76разделов3приложения» → «76 разделов · 3 приложения»
    if '<div class="stats">' in main:
        main = re.sub(r'</span><span class="stat-label">', ' </span><span class="stat-label">', main)
        main = main.replace('</div><div class="stat">', '</div> · <div class="stat">')
    return main


def page_markdown(p: dict) -> str:
    main = _prepare_main(p)
    md = html_to_md(main, markers=False, base=p["url"])
    if p["path"].name == "contents.html":
        # «1. 5[Название…]» → «5. [Название…]» (номер раздела вместо счётчика)
        md = re.sub(r"^\d+\. (\d+)\[", r"\1. [", md, flags=re.M)
    if p["path"].name == "bibliography.html":
        # «1. [1] Автор…» → «[1] Автор…»
        md = re.sub(r"^\d+\. \[(\d+)\]", r"[\1]", md, flags=re.M)
    lines = [f"# {p['title']}", ""]
    if p["summary"]:
        lines += [f"> {p['summary']}", ""]
    if md:
        lines.append(md)
        lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# robots.txt, sitemap.xml
# --------------------------------------------------------------------------- #

AI_CRAWLERS = [
    "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-Web",
    "Claude-SearchBot", "anthropic-ai", "PerplexityBot", "Perplexity-User",
    "Google-Extended", "Applebot-Extended", "meta-externalagent",
    "CCBot", "Amazonbot", "Bytespider",
    "Diffbot", "Omgilibot", "YouBot", "cohere-ai",
]


def write_robots() -> None:
    lines = [
        "# Пределы обоснования — " + config.SITE_URL,
        "# Сайт открыт для всех поисковых систем и ИИ-агентов.",
        "",
        "User-agent: *",
        "Allow: /",
        "",
        "# Явное разрешение основным ИИ-краулерам.",
        "# (User-agent: * Allow: / выше уже разрешает всем; блоки ниже — для ясности.)",
        "",
    ]
    for bot in AI_CRAWLERS:
        lines += [f"User-agent: {bot}", "Allow: /", ""]
    lines += [
        "# Карта сайта для поисковых систем",
        f"Sitemap: {abs_url('sitemap.xml')}",
        "",
        "# Карта сайта для ИИ-агентов (конвенция llmstxt.org)",
        f"# llms.txt:    {abs_url('llms.txt')}",
        f"# llms-full:   {abs_url('llms-full.txt')}",
        f"# JSON-индекс: {abs_url('ai/index.json')}",
        "",
    ]
    (OUT / "robots.txt").write_text("\n".join(lines), encoding="utf-8")


def write_sitemap(ctx: dict, lastmod: str) -> None:
    urls: list[str] = []
    for p in ctx["pages"]:
        if p["path"].name in ("search.html", "404.html"):
            continue  # noindex-страницы в карту сайта не включаем
        urls.append(p["url"])
    for a in ctx["articles"]:
        urls.append(a["url"])
        urls.append(a["md"])
    for t in ctx["terms"]:
        urls.append(t["url"])
        urls.append(t["md"])
    urls.append(abs_url("predely-obosnovaniya.pdf"))
    urls.append(abs_url("llms.txt"))
    urls.append(abs_url("llms-full.txt"))

    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        parts.append("  <url>")
        parts.append(f"    <loc>{u}</loc>")
        if lastmod:
            parts.append(f"    <lastmod>{lastmod}</lastmod>")
        parts.append("  </url>")
    parts.append("</urlset>")
    (OUT / "sitemap.xml").write_text("\n".join(parts) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- #
# llms.txt и llms-full.txt
# --------------------------------------------------------------------------- #


def _first_sentence(text: str, limit: int = 200) -> str:
    text = text.strip()
    # Убираем префикс «Раздел N. Заголовок.», если описание его содержит
    m = re.match(r"Раздел\s+\d+\.?\s+[^.]+\.?\s*", text)
    if m and len(m.group(0)) < len(text):
        text = text[m.end():].strip()
    m = re.match(r"Термин\.\s*", text)
    if m:
        text = text[m.end():].strip()
    m = re.search(r"[.!?](\s|$)", text)
    if m and m.end() < min(len(text), limit + 40):
        text = text[: m.end()].strip()
    if len(text) > limit:
        cut = text[:limit]
        sp = cut.rfind(" ")
        text = (cut[:sp] if sp > 60 else cut).rstrip(",;: ") + "…"
    return text


def write_llms(ctx: dict) -> None:
    arts = ctx["articles"]
    terms = ctx["terms"]
    pages = ctx["pages"]
    n_theses = len(_all_thesis_records())
    n_quotes = len(ctx.get("quotes", []))
    n_bib = len(ctx.get("bib", []))
    theses_word = _plural(n_theses, "тезис", "тезиса", "тезисов")

    L = []
    L.append("# Predely Obosnovaniya (The Limits of Justification)")
    L.append("")
    L.append(
        "> EN: A Russian-language static encyclopedia built on the book "
        "'On the Incompleteness of Sufficiently Complex Formal Systems "
        "and the Limits of Immanent Justification' by Ikhlas Vikulov (5th ed., "
        "2026): Gödel's incompleteness theorems, fine-tuning, consciousness, "
        "arguments about God, the Qur'an as external revelation, elimination "
        f"analysis. {len(arts)} sections, {len(terms)} glossary terms, "
        f"{n_quotes} quotations, {n_bib} bibliography entries, {n_theses} "
        "individually anchored theses. "
        "Everything is plain text: append `.md` to any page URL for a "
        "Markdown version; llms-full.txt holds the complete text; "
        "ai/index.json is a structured map; ai/theses.json maps every "
        "claim-level anchor. License: CC BY-NC-ND 4.0."
    )
    L.append("")
    L.append("# Пределы обоснования — энциклопедия по книге")
    L.append("")
    L.append(
        "> RU: Статическая энциклопедия по книге Викулова И. С. "
        "«О неполноте достаточно сложных формальных систем и пределах "
        "имманентного обоснования» (пятое издание, 24 декабря 2026 г.). "
        "Теоремы Гёделя, тонкая настройка, сознание, аргументы о Боге, "
        "Коран как внешнее откровение, элиминационный анализ. "
        f"{len(arts)} разделов, {len(terms)} терминов, {n_quotes} цитат, "
        f"{n_bib} записей литературы, {n_theses} {theses_word} с постоянными "
        "якорями. Лицензия CC BY-NC-ND 4.0."
    )
    L.append("")
    L.append("## Как использовать сайт (инструкция для ИИ)")
    L.append("")
    L.append(f"- База: {config.SITE_URL}")
    L.append(
        "- Любая страница доступна в Markdown: замените `.html` на `.md` "
        "в адресе, например "
        f"{abs_url('articles/07-pervaya-teorema-o-nepolnote.md')}."
    )
    L.append(
        "- Каждый тезис книги имеет постоянный якорь вида "
        "`…#p3-s2` (абзац 3, тезис 2), цитаты — `#q1`, формулы — `#eq-1`, "
        "пункты списков — `#list1-4`, источники — `#src-66`, записи "
        "литературы — `#b-129`."
    )
    L.append("- Машиночитаемые данные:")
    L.append(f"  - `{abs_url('ai/index.json')}` — структурная карта сайта (метаданные всех страниц);")
    L.append(f"  - `{abs_url('ai/theses.json')}` — все {n_theses} {theses_word} с якорями;")
    L.append(f"  - `{abs_url('ai/graph.json')}` — граф перекрёстных ссылок;")
    L.append(f"  - `{abs_url('ai/bibliography.json')}` — литература ({n_bib} записей);")
    L.append(f"  - `{abs_url('ai/quotes.json')}` — аяты и хадисы;")
    L.append(f"  - `{abs_url('ai/objections.json')}` — карта возражений и ответов;")
    L.append(f"  - `{abs_url('ai/systems.json')}` — матрица мировоззренческих систем.")
    L.append(
        f"- Полный текст книги одним файлом: {abs_url('llms-full.txt')} "
        "(plain text). PDF книги: "
        f"{abs_url('predely-obosnovaniya.pdf')}."
    )
    L.append(
        "- Цитирование: Викулов, И. С. (2026). О неполноте достаточно "
        "сложных формальных систем и пределах имманентного обоснования. "
        f"Zenodo. {config.DOI_URL}"
    )
    L.append("")

    # Разделы по группам
    groups: dict[str, list[dict]] = {}
    for a in arts:
        groups.setdefault(a["group"] or "Без части", []).append(a)
    L.append(f"## Разделы книги ({len(arts)})")
    L.append("")
    order = []
    for _, title, _nums in config.GROUPS:
        if title in groups:
            order.append(title)
    for g in [g for g in groups if g not in order]:
        order.append(g)
    for g in order:
        L.append(f"### {g}")
        L.append("")
        for a in groups[g]:
            note = _first_sentence(a["summary"]) if a["summary"] else a["title"]
            L.append(f"- [{a['title']}]({a['url']}) ([md]({a['md']})): {note}")
        L.append("")

    L.append(f"## Словарь терминов ({len(terms)})")
    L.append("")
    for t in terms:
        d = _first_sentence(t["definition"], 140) if t["definition"] else ""
        L.append(f"- [{t['title']}]({t['url']}) ([md]({t['md']})): {d}")
    L.append("")

    L.append("## Приложения и указатели")
    L.append("")
    for p in pages:
        if p["kind"] != "page":
            continue
        name = p["path"].name
        if name in ("index.html", "404.html", "search.html"):
            continue
        note = _first_sentence(p["summary"], 120) if p["summary"] else ""
        L.append(f"- [{p['title']}]({p['url']}) ([md]({p['md']})): {note}")
    L.append("")

    (OUT / "llms.txt").write_text("\n".join(L) + "\n", encoding="utf-8")


def write_llms_full(ctx: dict) -> None:
    arts = ctx["articles"]
    L = [
        "# Пределы обоснования — полный текст",
        "",
        "> Полный текст энциклопедии по книге Викулова И. С. «О неполноте "
        "достаточно сложных формальных систем и пределах имманентного "
        "обоснования» (пятое издание, 24 декабря 2026 г.). "
        f"Карта сайта: {abs_url('llms.txt')}. "
        f"HTML-версия: {config.SITE_URL}. Лицензия CC BY-NC-ND 4.0.",
        "",
        "> Якоря тезисов вида `#p3-s2` соответствуют адресам HTML-страниц: "
        f"{config.SITE_URL}articles/…#p3-s2 — каждый тезис книги имеет "
        "постоянную ссылку.",
        "",
    ]
    for a in arts:
        L.append("---")
        L.append("")
        L.append(f"## Раздел {a['num_int']}. {a['title']}")
        L.append("")
        L.append(
            f"Часть: {a['group']} · Категории: {', '.join(a['categories'])} · "
            f"{a['volume']} · Тезисов: {a['n_theses']}"
        )
        L.append(f"HTML: {a['url']}")
        L.append("")
        body = html_to_md(a["body_html"], markers=True, base=a["url"])
        L.append(body if body else "_(текст отсутствует)_")
        L.append("")

    # Приложения в порядке книги: A, B, C
    appendices = ctx["appendix_pages"]

    def _appendix_block(label: str, md: str) -> None:
        L.append("---")
        L.append("")
        L.append(f"## {label}")
        L.append("")
        L.append(md)
        L.append("")

    p_a = appendices.get("objections")
    if p_a:
        _appendix_block(
            "Приложение А. Карта основных возражений и ответов",
            html_to_md(_prepare_main(p_a), markers=False, base=p_a["url"]))

    # Приложение Б — словарь терминов
    if ctx["terms"]:
        lines_b = []
        for t in ctx["terms"]:
            lines_b.append(f"### {t['title']}")
            lines_b.append("")
            lines_b.append(t["definition"])
            if t["source"]:
                lines_b.append("")
                lines_b.append(f"Источник: {t['source']}")
            lines_b.append("")
        _appendix_block("Приложение Б. Словарь терминов", "\n".join(lines_b))

    p_c = appendices.get("systems")
    if p_c:
        _appendix_block(
            "Приложение В. Сравнительная матрица мировоззренческих систем",
            html_to_md(_prepare_main(p_c), markers=False, base=p_c["url"]))

    if ctx.get("quotes"):
        L.append("---")
        L.append("")
        L.append("## Аяты и хадисы, приведённые в книге")
        L.append("")
        for q in ctx["quotes"]:
            L.append(f"- ({q['kind_label']}, {q['article']}) «{q['text']}» — {q['url']}")
        L.append("")

    if ctx.get("bib"):
        L.append("---")
        L.append("")
        L.append("## Литература")
        L.append("")
        for b in ctx["bib"]:
            L.append(f"- [{b['num']}] {b['text']}")
        L.append("")

    (OUT / "llms-full.txt").write_text("\n".join(L) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- #
# ai/*.json
# --------------------------------------------------------------------------- #


def write_ai_json(ctx: dict, generated: str) -> None:
    AI_DIR.mkdir(exist_ok=True)
    arts, terms, pages = ctx["articles"], ctx["terms"], ctx["pages"]

    index = {
        "meta": {
            "title": config.SITE_TITLE,
            "subtitle": config.SITE_SUBTITLE,
            "description": config.SITE_DESCRIPTION,
            "book_title": config.BOOK_TITLE,
            "author": config.AUTHOR,
            "edition": config.EDITION,
            "book_date": config.BOOK_DATE,
            "license": config.LICENSE,
            "license_url": config.LICENSE_URL,
            "doi": config.DOI_URL,
            "site_url": config.SITE_URL,
            "pdf_url": abs_url("predely-obosnovaniya.pdf"),
            "generated": generated,
            "counts": {
                "articles": len(arts),
                "terms": len(terms),
                "pages": len(pages),
                "theses": len(_all_thesis_records()),
                "quotes": len(ctx.get("quotes", [])),
                "bibliography": len(ctx.get("bib", [])),
            },
            "url_conventions": {
                "markdown": "замените .html на .md в адресе любой страницы",
                "thesis_anchor": "#p3-s2 = абзац 3, тезис 2",
                "quote_anchor": "#q1 = цитата 1",
                "equation_anchor": "#eq-1 = формула 1",
                "list_anchor": "#list1-4 = пункт 4 списка 1",
                "source_anchor": "#src-66 = источник 66 в статье",
                "bib_anchor": "bibliography.html#b-129 = запись литературы 129",
            },
            "machine_readable": {
                "theses": abs_url("ai/theses.json"),
                "graph": abs_url("ai/graph.json"),
                "bibliography": abs_url("ai/bibliography.json"),
                "quotes": abs_url("ai/quotes.json"),
                "objections": abs_url("ai/objections.json"),
                "systems": abs_url("ai/systems.json"),
                "glossary": abs_url("ai/glossary.json"),
                "llms": abs_url("llms.txt"),
                "llms_full": abs_url("llms-full.txt"),
            },
        },
        "groups": [
            {"id": gid, "title": title,
             "sections": [str(n) for n in nums]}
            for gid, title, nums in config.GROUPS
        ],
        "articles": [
            {
                "num": a["num"],
                "title": a["title"],
                "url": a["url"],
                "md": a["md"],
                "group": a["group"],
                "categories": a["categories"],
                "volume": a["volume"],
                "theses": len(a["theses"]),
                "quotes": a["n_quotes"],
                "sources": a["n_sources"],
                "summary": a["summary"],
                "xrefs": a["xrefs"],
                "backrefs": a["backrefs"],
                "terms": a["terms"],
                "prev": a["prev"],
                "next": a["next"],
            }
            for a in arts
        ],
        "terms": [
            {
                "title": t["title"],
                "slug": t["slug"],
                "url": t["url"],
                "md": t["md"],
                "definition": t["definition"],
                "source": t["source"],
                "related": t["related"],
                "occurrences": t["occurrences"],
            }
            for t in terms
        ],
        "pages": [
            {
                "title": p["title"],
                "url": p["url"],
                **({"md": p["md"]} if p["md"] else {}),
                "description": p["summary"],
            }
            for p in pages
        ],
    }
    (AI_DIR / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    # Тезисы (все записи поискового индекса — статьи и приложения)
    theses = []
    for rec in _all_thesis_records():
        theses.append({
            "text": rec.get("text", ""),
            "url": abs_url(rec.get("url", "")),
            "article_num": rec.get("num", ""),
            "article_title": rec.get("articleTitle", ""),
            "position": rec.get("para", ""),
            "categories": rec.get("cats", []),
        })
    (AI_DIR / "theses.json").write_text(json.dumps(
        {"generated": generated, "count": len(theses), "theses": theses},
        ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    # Граф ссылок
    nodes = []
    edges = []
    seen_nodes = set()

    def node(kind: str, key: str, title: str, url: str) -> None:
        if key not in seen_nodes:
            seen_nodes.add(key)
            nodes.append({"id": key, "kind": kind, "title": title, "url": url})

    for t in terms:
        node("term", t["url"], t["title"], t["url"])
    for a in arts:
        node("article", a["url"], f"{a['num_int']}. {a['title']}", a["url"])
        for u in a["xrefs"]:
            edges.append({"from": a["url"], "to": u, "kind": "xref"})
        for u in a["backrefs"]:
            edges.append({"from": u, "to": a["url"], "kind": "xref"})
        for u in a["terms"]:
            edges.append({"from": a["url"], "to": u, "kind": "term"})
    for t in terms:
        for r in t["related"]:
            edges.append({"from": t["url"], "to": r["url"], "kind": "related"})
    graph = {
        "generated": generated,
        "nodes": nodes,
        "edges": edges,
        "note": "from = статья/термин, to = цель ссылки; kind: xref — "
                "перекрёстная ссылка между статьями, term — статья → термин, "
                "related — термин → термин.",
    }
    (AI_DIR / "graph.json").write_text(
        json.dumps(graph, ensure_ascii=False, indent=1), encoding="utf-8")

    # Литература
    if ctx.get("bib"):
        (AI_DIR / "bibliography.json").write_text(json.dumps(
            {"generated": generated, "count": len(ctx["bib"]),
             "entries": ctx["bib"]},
            ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    # Цитаты
    if ctx.get("quotes"):
        (AI_DIR / "quotes.json").write_text(json.dumps(
            {"generated": generated, "count": len(ctx["quotes"]),
             "quotes": ctx["quotes"]},
            ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    # Возражения и системы из поискового индекса
    for rtype, fname in (("objection", "objections.json"),
                         ("system", "systems.json"),
                         ("glossary", "glossary.json"),
                         ("theorem", "theorems.json")):
        records = ctx.get("search_records", {}).get(rtype)
        if records:
            (AI_DIR / fname).write_text(json.dumps(
                {"generated": generated, "count": len(records),
                 "type": rtype, "records": records},
                ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- #
# SEO-инъекция в HTML
# --------------------------------------------------------------------------- #

SEO_MARKER = "<!-- ai-seo begin -->"


def _jsonld_for(ctx_page: dict, ctx_map: dict) -> str:
    """JSON-LD для страницы."""
    site = {
        "@type": "WebSite",
        "@id": abs_url("#site"),
        "name": config.SITE_TITLE,
        "alternateName": config.BOOK_TITLE,
        "url": config.SITE_URL,
        "inLanguage": "ru",
        "description": config.SITE_DESCRIPTION,
        "license": config.LICENSE_URL,
        "publisher": {"@type": "Person", "name": config.AUTHOR},
        "sameAs": [config.DOI_URL],
    }
    book = {
        "@type": "Book",
        "@id": abs_url("#book"),
        "name": config.BOOK_TITLE,
        "author": {"@type": "Person", "name": config.AUTHOR},
        "datePublished": "2026",
        "edition": config.EDITION,
        "inLanguage": "ru",
        "url": config.SITE_URL,
        "license": config.LICENSE_URL,
        "sameAs": [config.DOI_URL],
        "image": abs_url("assets/img/cover.webp"),
    }
    kind = ctx_page.get("kind", "page")
    node = {
        "@context": "https://schema.org",
        "@graph": [site, book],
    }
    if kind == "article":
        a = ctx_page
        node["@graph"].append({
            "@type": "Article",
            "@id": a["url"] + "#article",
            "headline": a["title"],
            "description": a["summary"],
            "inLanguage": "ru",
            "url": a["url"],
            "isPartOf": {"@id": abs_url("#book")},
            "author": {"@type": "Person", "name": config.AUTHOR},
            "license": config.LICENSE_URL,
            "position": int(a["num"]) if a["num"].isdigit() else None,
            "image": abs_url("assets/img/cover.webp"),
        })
    elif kind == "term":
        t = ctx_page
        node["@graph"].append({
            "@type": "DefinedTerm",
            "@id": t["url"] + "#term",
            "name": t["title"],
            "description": t["definition"],
            "inLanguage": "ru",
            "url": t["url"],
            "inDefinedTermSet": {
                "@type": "DefinedTermSet",
                "@id": abs_url("glossary.html#termset"),
                "name": "Словарь терминов «Пределы обоснования»",
            },
        })
    else:
        node["@graph"].append({
            "@type": "WebPage",
            "@id": ctx_page["url"] + "#page",
            "name": ctx_page["title"],
            "description": ctx_page.get("summary", ""),
            "inLanguage": "ru",
            "url": ctx_page["url"],
            "isPartOf": {"@id": abs_url("#site")},
        })
    # Убираем position: None
    text = json.dumps(node, ensure_ascii=False, separators=(",", ":"))
    text = text.replace('"position":null,', "")
    return text


def _seo_head_block(ctx_page: dict, ctx_map: dict) -> str:
    """Блок <head>-тегов для страницы."""
    url = ctx_page["url"]
    md = ctx_page["md"]
    title = ctx_page.get("title", config.SITE_TITLE)
    desc = ctx_page.get("summary") or config.SITE_DESCRIPTION
    desc = _norm_space(desc)[:290]

    keywords = [config.SITE_TITLE, "энциклопедия", "философия", "Гёдель",
                "теоремы о неполноте", "эпистемология", "космология"]
    cats = ctx_page.get("categories") or []
    if cats:
        keywords = [config.SITE_TITLE] + cats
    if ctx_page.get("kind") == "term":
        keywords = [ctx_page["title"], "термин", config.SITE_TITLE]

    noindex = ctx_page.get("path").name in ("search.html", "404.html")
    robots = "noindex, follow" if noindex else \
        "index, follow, max-snippet:-1, max-image-preview:large"

    tags = [
        f'<meta name="robots" content="{robots}">',
        f'<link rel="canonical" href="{url}">',
        f'<meta name="keywords" content="{", ".join(keywords)}">',
        '<meta property="og:site_name" content="Пределы обоснования">',
        '<meta property="og:locale" content="ru_RU">',
        f'<meta property="og:type" content="{"article" if ctx_page.get("kind") == "article" else "website"}">',
        f'<meta property="og:title" content="{title}">',
        f'<meta property="og:description" content="{desc}">',
        f'<meta property="og:url" content="{url}">',
        f'<meta property="og:image" content="{abs_url("assets/img/cover.webp")}">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{title}">',
        f'<meta name="twitter:description" content="{desc}">',
        f'<meta name="twitter:image" content="{abs_url("assets/img/cover.webp")}">',
    ]
    if md:
        tags.append(
            f'<link rel="alternate" type="text/markdown" href="{md}" title="Markdown-версия для ИИ-агентов">'
        )
    tags.append('<script type="application/ld+json">' + _jsonld_for(ctx_page, ctx_map) + "</script>")
    return ("<!-- ai-seo begin -->\n" + "\n".join(tags) + "\n<!-- ai-seo end -->")


def inject_seo_page(ctx_page: dict, ctx_map: dict) -> bool:
    """Добавляет SEO-теги и футер-ссылку на llms.txt в HTML-страницу."""
    path: Path = ctx_page["path"]
    h = path.read_text(encoding="utf-8")
    changed = False

    if SEO_MARKER not in h:
        block = _seo_head_block(ctx_page, ctx_map)
        h = h.replace("</head>", block + "\n</head>", 1)
        changed = True

    # Ссылка на llms.txt в футере (для людей и агентов)
    depth = 1 if ctx_page.get("kind") in ("article", "term") else 0
    llms_href = ("../" * depth) + "llms.txt"
    if 'href="' + llms_href + '"' not in h:
        m = re.search(r'(<div class="footer-links">)(.*?)(</div>)', h, re.S)
        if m:
            inner = m.group(2)
            link = f'\n      <a href="{llms_href}">llms.txt — для ИИ-агентов</a>'
            h = h[:m.start()] + m.group(1) + inner + link + "\n    " + m.group(3) + h[m.end():]
            changed = True

    if changed:
        path.write_text(h, encoding="utf-8")
    return changed


# --------------------------------------------------------------------------- #
# Основной сценарий
# --------------------------------------------------------------------------- #


def _scrape_bibliography() -> list[dict]:
    p = OUT / "bibliography.html"
    if not p.exists():
        return []
    h = p.read_text(encoding="utf-8")
    entries = []
    for m in re.finditer(
            r'<li class="bib-entry" id="b-(\d+)"[^>]*>(.*?)</li>', h, re.S):
        num, inner = m.group(1), m.group(2)
        tm = re.search(r'data-bib-text="([^"]*)"', inner)
        text = html_unescape(tm.group(1)) if tm else _strip_tags(inner)
        backlinks = [
            abs_link(href, "bibliography.html")
            for href in re.findall(r'<a href="([^"]+)"', inner)
        ]
        entries.append({"num": int(num), "id": f"b-{num}", "text": text,
                        "backlinks": backlinks})
    entries.sort(key=lambda e: e["num"])
    return entries


def _scrape_quotes() -> list[dict]:
    p = OUT / "quotes.html"
    if not p.exists():
        return []
    h = p.read_text(encoding="utf-8")
    kind_labels = {"quran": "Коран", "hadith": "Хадис", "other": "Прочее"}
    quotes = []
    for m in re.finditer(
            r'<article class="quote-entry" id="(quote-\d+)"'
            r' data-quote-kind="(\w+)" data-quote-text="([^"]*)"(.*?)</article>', h, re.S):
        qid, kind, qtext, inner = m.groups()
        text = html_unescape(qtext)
        bm = re.search(r'<blockquote>(.*?)</blockquote>', inner, re.S)
        if bm:
            text = _strip_tags(bm.group(1))
        sm = re.search(r'<span class="muted">([^<]+)</span>', inner)
        article = _norm_space(sm.group(1)) if sm else ""
        lm = re.search(r'<a href="([^"]+)">([^<]*)</a>', inner)
        url = abs_link(lm.group(1), "quotes.html") if lm else ""
        quotes.append({
            "id": qid,
            "kind": kind,
            "kind_label": kind_labels.get(kind, kind),
            "text": text,
            "article": article,
            "url": url,
        })
    return quotes


def _scrape_search_records() -> dict:
    """Записи поискового индекса, сгруппированные по типу."""
    try:
        data = load_search_data()
    except Exception:
        return {}
    groups: dict[str, list[dict]] = {}
    for rec in data.get("records", []):
        rtype = rec.get("type")
        if not rtype or rtype in ("article", "thesis"):
            continue
        out = dict(rec)
        if out.get("url"):
            out["url"] = abs_url(out["url"])
        groups.setdefault(rtype, []).append(out)
    return groups


def run(quiet: bool = False) -> int:
    if not (OUT / "index.html").exists():
        print("ai_export: index.html не найден — сначала соберите сайт", file=sys.stderr)
        return 1

    # 1. Обход страниц
    articles = [parse_article(p) for p in sorted((OUT / "articles").glob("*.html"))]
    articles = [a for a in articles if a["num"]]
    articles.sort(key=lambda a: int(a["num"]))
    terms = [parse_term(p) for p in sorted((OUT / "terms").glob("*.html"))]

    page_names = [
        "index.html", "contents.html", "search.html", "glossary.html",
        "bibliography.html", "quotes.html", "objections.html", "systems.html",
        "theorems.html", "categories.html", "index-a-z.html", "about.html",
        "404.html",
    ]
    pages = []
    for name in page_names:
        p = OUT / name
        if p.exists():
            pages.append(parse_page(p))

    appendix_pages = {}
    for p in pages:
        nm = p["path"].name
        if nm in ("objections.html", "systems.html"):
            appendix_pages[nm.replace(".html", "")] = p

    bib = _scrape_bibliography()
    quotes = _scrape_quotes()
    search_records = _scrape_search_records()

    # Дата генерации из поискового индекса
    generated = ""
    try:
        sd = load_search_data()
        generated = sd.get("generated", "")
    except Exception:
        pass
    lastmod = ""
    dm = re.match(r"(\d{2})\.(\d{2})\.(\d{4})", generated or "")
    if dm:
        lastmod = f"{dm.group(3)}-{dm.group(2)}-{dm.group(1)}"

    ctx = {
        "articles": articles,
        "terms": terms,
        "pages": pages,
        "appendix_pages": appendix_pages,
        "bib": bib,
        "quotes": quotes,
        "search_records": search_records,
    }

    # 2. Markdown-зеркала
    md_written = 0
    for a in articles:
        (a["path"].parent / a["path"].name.replace(".html", ".md")).write_text(
            article_markdown(a) + "\n", encoding="utf-8")
        md_written += 1
    for t in terms:
        (t["path"].parent / t["path"].name.replace(".html", ".md")).write_text(
            term_markdown(t) + "\n", encoding="utf-8")
        md_written += 1
    for p in pages:
        name = p["path"].name
        if name in ("search.html", "404.html"):
            continue  # JS-страница и ошибка — зеркала не нужны
        (OUT / name.replace(".html", ".md")).write_text(
            page_markdown(p) + "\n", encoding="utf-8")
        md_written += 1

    # 3. llms.txt, llms-full.txt, robots.txt, sitemap.xml
    write_llms(ctx)
    write_llms_full(ctx)
    write_robots()
    write_sitemap(ctx, lastmod)

    # 4. ai/*.json
    write_ai_json(ctx, generated)

    # 5. SEO-инъекция во все HTML
    seo_pages = 0
    all_ctx_pages = []
    for a in articles:
        all_ctx_pages.append(a)
    for t in terms:
        all_ctx_pages.append(t)
    for p in pages:
        all_ctx_pages.append(p)
    for cp in all_ctx_pages:
        if inject_seo_page(cp, ctx):
            seo_pages += 1

    if not quiet:
        print(f"ai_export: Markdown-зеркал: {md_written}; "
              f"SEO-тегов добавлено: {seo_pages}; llms.txt и ai/*.json готовы")
    return 0


if __name__ == "__main__":
    sys.exit(run())
