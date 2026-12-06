# scraper-py

## arxiv_api: clientul arXiv API

Sursă: https://info.arxiv.org/help/api/user-manual.html și https://info.arxiv.org/help/api/tou.html.

- Endpoint: `https://export.arxiv.org/api/query` (gazda dedicată pentru acces automat).
- Interogare: `cat:<cod> AND submittedDate:[YYYYMMDD0000 TO YYYYMMDD2359]` (GMT), sortare `submittedDate` (descrescător în harvester: cele mai noi întâi).
- Paginare: `max_results` ≤ 2000 pe cerere, `start + max_results` ≤ 30000 pe interogare.
- `RateLimiter`: cel puțin 3 secunde între cereri, o singură conexiune (cereri secvențiale).
- HTTP 403 → `ArxivForbidden`, fără reîncercări. Alte erori HTTP sau de rețea → `ArxivApiError`, fără reîncercări.
- Erorile API vin ca feed Atom cu o intrare al cărei `id` începe cu `http://arxiv.org/api/errors`; se transformă în `ArxivApiError`.
- Pagină goală înainte de `totalResults` → `ArxivApiError` (intervalul se marchează eșuat și se reia), nu oprire tăcută.
- Toate cererile procesului (API și PDF) trebuie să treacă prin aceeași instanță `RateLimiter`.
- Intrările cu `published` < 2000-01-01 se ignoră.
- `Entry`: `arxiv_id` (fără versiune), `version` (ultima, din link-ul `alternate`), `title`, `published`, `updated`, `primary_category`, `categories`, `pdf_url`.

OAI-PMH nu este implementat: detaliile lui (URL de bază, seturi, formate) nu se află în sursele de adevăr ale proiectului.

## harvester: recoltare cu stare persistentă

- `new_state(until)` → `{"windows": [["2000-01-01", until]], "offset": 0}`; starea se salvează în SQLite după fiecare pagină.
- `harvest_step(client, categorie, stare)` face exact o cerere și întoarce `(intrări, stare_nouă, terminat)`; nu modifică starea primită.
- Fereastra curentă este ultima din listă. Dacă are peste 30000 de rezultate, se împarte în două, cu jumătatea mai nouă deasupra, ca ordinea de la nou la vechi să se păstreze.
- După o întrerupere, pasul următor reia exact din `offset`-ul salvat.

## queue_db: coada SQLite

Fișier: `db_path` din `config.json`. Mod WAL, `synchronous=FULL`; fiecare scriere este o tranzacție `BEGIN IMMEDIATE`, deci o întrerupere de curent lasă baza în ultima stare confirmată.

| Tabel | Conținut |
|---|---|
| `articles` | un rând per articol: ultima versiune, metadate, `status` (`pending`, `done`, `failed`, `skipped`), cale, SHA-256, dimensiune, eroare, încercări |
| `memberships` | (subcategorie `cs.*`, articol): baza pentru `index.csv`, inclusiv cross-list-uri |
| `harvest` | starea harvester-ului per subcategorie (JSON) și `finished` |
| `settings` | valori JSON: tranșa de zi, blocarea la 403 etc. |

Reguli:
- Un articol devine `pending` doar la recoltarea propriei categorii primare și doar cât timp `pending + done` < plafon; altfel `skipped`.
- Cross-list-urile și articolele cu categorie primară din afara `cs` rămân `skipped` (apar doar în `index.csv`).
- `record_page` salvează intrările paginii și starea harvester-ului în aceeași tranzacție.
- Mărirea plafonului (`apply_cap`) promovează cele mai noi articole `skipped` și redeschide recoltarea.
- `next_pending` alege categoria cu cele mai puține PDF-uri `done`, apoi cel mai nou articol.
- `estimate`: PDF-uri rămase × `pdf_interval_seconds` și × dimensiunea medie descărcată (2 MB până la primele date reale).

## organizer: foldere, nume, index

- Folder: `CS\<nume exact al subcategoriei>` (din `categories.py`), creat automat.
- Nume: `<id>v<n> - <titlu>.pdf`; `/` din identificatorii vechi devine `_`; caracterele interzise în Windows (`<>:"/\|?*`, control) se elimină; titlul se scurtează ca și calea `.pdf.part` să aibă cel mult 259 de caractere.
- `index.csv` (UTF-8 cu BOM, se deschide corect în Excel) în fiecare subcategorie: toate articolele care o au în `categories`, inclusiv cross-list-urile; coloana `file` arată calea relativă la `CS` pentru PDF-urile descărcate. Se scrie în `.tmp` și se înlocuiește atomic.
- `cleanup_parts`: șterge fișierele `.part` rămase după o întrerupere (rulat la pornire).
