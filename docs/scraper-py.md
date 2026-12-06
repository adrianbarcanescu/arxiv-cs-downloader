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
