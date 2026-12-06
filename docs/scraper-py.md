# scraper-py

## arxiv_api: clientul arXiv API

Sursă: https://info.arxiv.org/help/api/user-manual.html și https://info.arxiv.org/help/api/tou.html.

- Endpoint: `https://export.arxiv.org/api/query` (gazda dedicată pentru acces automat).
- Interogare: `cat:<cod> AND submittedDate:[YYYYMMDD0000 TO YYYYMMDD2359]` (GMT), sortare `submittedDate` (descrescător în harvester: cele mai noi întâi).
- Paginare: `max_results` ≤ 2000 pe cerere, `start + max_results` ≤ 30000 pe interogare.
- `RateLimiter`: intervalul se măsoară de la **sfârșitul** cererii anterioare (`done()`), iar momentul ei se salvează în SQLite și se reîncarcă la pornire, deci ritmul se respectă și după repornire sau crash. O singură conexiune (cereri secvențiale).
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

## downloader: PDF-uri

- URL: `https://export.arxiv.org/pdf/<id>v<n>` (decizia 2), o singură conexiune.
- Înaintea fiecărei cereri: `pdf_limiter` (≥ 15 s între PDF-uri) și `global_limiter` (≥ 3 s față de orice altă cerere, inclusiv API).
- Flux: `.part` (cu `fsync`) → `pdfcheck_verify` (C) → `pdfcheck_rename` atomic → `mark_done` în tranzacție → `index.csv` actualizat în toate subcategoriile articolului.
- Dacă PDF-ul final există deja și e valid (crash între redenumire și scrierea în bază), se marchează `done` fără nicio cerere.
- HTTP 403 → `ArxivForbidden`, propagat imediat; `.part` se șterge, articolul rămâne `pending`.
- 404 și alte erori definitive, sau conținut care nu e PDF → `failed` cu motivul.
- 408/429/5xx, erori de rețea, `Content-Length` nerespectat, redenumire blocată (antivirus) sau erori de disc → `TransientDownloadError`; după 3 încercări → `failed`. O cale imposibilă (folder prea lung) → `failed` imediat.
- `index.csv` blocat (ex. deschis în Excel) nu oprește descărcarea: se scrie un avertisment în jurnal și indexul se reface la următoarea actualizare.

## worker: un pas de lucru

`Worker.step()` face exact o unitate de lucru și întoarce `(acțiune, detaliu)`:
1. dacă există blocare 403 salvată → `("blocked", motiv)`, fără nicio cerere;
2. prima subcategorie care mai are nevoie de metadate → o pagină (`max_results` = min(2000, max(100, 2 × plafon)));
3. altfel următorul PDF `pending` → descărcare;
4. altfel `("idle", "")`.

Erorile API tranzitorii se propagă (runner-ul aplică backoff); după 5 la rând pe aceeași subcategorie, recoltarea ei se suspendă (motivul în `settings.harvest_failed`) și se reia la următoarea pornire. După fiecare descărcare se reaplică plafonul, deci un PDF `failed` eliberează locul pentru următorul articol `skipped`. `retry_failed()` repune articolele eșuate în coadă doar cât permite plafonul. `prepare()` rulează la pornire: șterge `.part`, aplică plafonul curent, rescrie `index.csv`. Blocarea 403 se ridică doar manual (`clear_block`, buton în UI).

### Limită cunoscută: `index.csv`

Indexul conține articolele întâlnite în timpul recoltării, adică cele mai noi articole ale subcategoriei până la atingerea plafonului, plus cross-list-urile lor, nu tot catalogul subcategoriei. Un index complet ar cere recoltarea în masă a metadatelor prin API, iar `bulk_data.html` recomandă pentru asta alte mecanisme.
