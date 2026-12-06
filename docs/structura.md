# Structura proiectului

```
core-c/        pdfcheck (C11, DLL MinGW-w64, apelat prin ctypes)
scraper-py/    pachetul Python arxivdl
ui/            HTML, CSS, JS
docs/          câte o secțiune per modul
tests/         pytest și teste C
data/          baza SQLite (local, exclus din Git)
config.json    configurație locală (exclus din Git)
```

Documentație per modul: [core-c](core-c.md), [scraper-py](scraper-py.md), [programator](programator.md), [server și UI](server-ui.md).

## Configurație

`config.json` se creează copiind `config.example.json` și se încarcă prin `arxivdl.config.load_config(path)`, care întoarce un `Config` (NamedTuple) sau ridică `ConfigError`.

| Cheie | Tip | Regulă |
|---|---|---|
| `pdf_root` | cale | folderul-mamă al PDF-urilor (`Documentatie\CS`) |
| `db_path` | cale | fișierul SQLite al cozii |
| `min_submitted_date` | `YYYY-MM-DD` | cel puțin `2000-01-01` |
| `request_interval_seconds` | număr | cel puțin 3 |
| `pdf_interval_seconds` | număr | cel puțin 15 (`Crawl-delay` din `arxiv.org/robots.txt`) |
| `per_category_limit` | întreg 1–1 000 000 | plafon obligatoriu per subcategorie (implicit 500; se schimbă și din UI) |
| `night_start`, `night_end` | `HH:MM` | fereastra de noapte, ora locală (implicit 22:00–06:00) |
| `tranche_minutes` | întreg 1–480 | durata unei tranșe de zi (implicit 60) |
| `categories` | listă de coduri | goală = toate cele 40 de subcategorii `cs.*` |
| `server_host` | text | doar `127.0.0.1` |
| `server_port` | întreg | 1024–65535 |

Subcategoriile (cod → nume folder) sunt în `scraper-py/arxivdl/categories.py`.

## Teste

```
python -m pytest
```
