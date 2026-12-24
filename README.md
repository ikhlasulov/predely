<p align="center">
  <img src="assets/favicon.svg" alt="Пределы обоснования" width="120"/>
</p>

<h1 align="center">Пределы обоснования</h1>

<p align="center">
  Статическая энциклопедия по книге Викулова И. С.<br>
  «О неполноте достаточно сложных формальных систем и пределах имманентного обоснования».
</p>

<p align="center">
  <a href="https://creativecommons.org/licenses/by-nc-nd/4.0/"><img src="https://img.shields.io/badge/License-CC%20BY--NC--ND%204.0-lightgrey.svg" alt="License: CC BY-NC-ND 4.0"/></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3-3776AB?logo=python&amp;logoColor=white" alt="Python 3"/></a>
  <a href="https://pages.github.com/"><img src="https://img.shields.io/badge/GitHub%20Pages-live-222222?logo=githubpages&amp;logoColor=white" alt="GitHub Pages"/></a>
  <a href="https://doi.org/10.5281/zenodo.25596821"><img src="https://img.shields.io/badge/DOI-10.5281%2Fzenodo.25596821-blue" alt="DOI"/></a>
</p>

<p align="center"><strong>Сайт:</strong> <a href="https://ikhlasulov.github.io/predely/">ikhlasulov.github.io/predely</a><br>
<strong>Для старых браузеров (IE11):</strong> <a href="https://ikhlasulov.github.io/predely-legacy/">ikhlasulov.github.io/predely-legacy</a></p>

<p align="center">
  <img src="assets/img/cover.webp" alt="Обложка книги «Пределы обоснования»" width="260"/>
</p>

## Что в репозитории

- `index.html`, `contents.html`, `search.html` — главная, содержание и поиск;
- `articles/` — 76 статей по разделам книги (+ Markdown-зеркала `.md`);
- `terms/` — словарные статьи (+ Markdown-зеркала `.md`);
- `assets/` — CSS, JavaScript, KaTeX, шрифты, поисковый индекс;
- `predely-obosnovaniya.pdf` — готовая книга в PDF;
- `_build/` — генератор сайта на Python;
- `llms.txt`, `llms-full.txt`, `ai/` — слой для ИИ-агентов (см. ниже);
- `robots.txt`, `sitemap.xml` — доступ для поисковых систем и ИИ-краулеров.

## Доступ для ИИ-агентов и веб-поиска

Сайт открыт для ИИ (ChatGPT, Claude, Perplexity, Gemini и другие) и не требует
скраппинга HTML:

- **`llms.txt`** — карта сайта по конвенции [llmstxt.org](https://llmstxt.org):
  обзор проекта, полный перечень разделов и терминов, правила адресации;
- **`llms-full.txt`** — полный текст книги одним файлом (~1 МБ);
- **Markdown-зеркала** — любая страница доступна в Markdown: замените
  `.html` на `.md` в адресе (например `articles/07-pervaya-teorema-o-nepolnote.md`);
- **`ai/index.json`** — структурная карта сайта с метаданными всех страниц;
- **`ai/theses.json`** — все тезисы книги с постоянными якорями вида `#p3-s2`
  (абзац 3, тезис 2); также `graph.json` (граф ссылок), `bibliography.json`,
  `quotes.json`, `objections.json`, `systems.json`, `glossary.json`;
- **SEO**: каждая страница снабжена canonical, Open Graph, Twitter Card и
  JSON-LD (Article/Book/WebSite); `robots.txt` явно разрешает ИИ-краулеры.

Слой генерируется модулем `_build/ai_export.py` — он запускается
автоматически в конце основной сборки, либо отдельно:

```bash
python3 -m _build.ai_export
```

Подробности для агентных ИИ, работающих с кодом, — в [`AGENTS.md`](AGENTS.md).

## Сборка

Генератор читает `book.tex` из пути, заданного переменной окружения
`PREDELY_SOURCE_FILE` (по умолчанию — `source/book.tex`), и пересобирает
статьи, словарь, поисковый индекс и основные страницы:

```bash
PREDELY_SOURCE_FILE=/path/to/book.tex python3 -m _build.build
```

Также можно задать `PREDELY_COVER_FILE` (полная вертикальная обложка книги,
например страница 1 готового PDF, а не исходная иллюстрация `cover.png`),
`PREDELY_COVER_JSON` и `PREDELY_PDF_FILE`.

Локальный просмотр:

```bash
python3 -m http.server 8000
```

и открыть <http://localhost:8000/>.

## Цитирование

Викулов, И. С. (2026). *О неполноте достаточно сложных формальных систем и пределах имманентного обоснования*. Zenodo. https://doi.org/10.5281/zenodo.25596821

## Лицензия

Текст книги распространяется на условиях
[CC BY-NC-ND 4.0](https://creativecommons.org/licenses/by-nc-nd/4.0/).
