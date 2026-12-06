# scraper-py

## arxiv_api: clientul arXiv API

Sursă: https://info.arxiv.org/help/api/user-manual.html și https://info.arxiv.org/help/api/tou.html.

- Endpoint: `https://export.arxiv.org/api/query` (gazda dedicată pentru acces automat).
- Interogare: `cat:<cod> AND submittedDate:[YYYYMMDD0000 TO YYYYMMDD2359]` (GMT), sortare `submittedDate` crescător.
- Paginare: `max_results` ≤ 2000 pe cerere, `start + max_results` ≤ 30000 pe interogare.
- `harvest(client, categorie, de_la, pana_la)` parcurge paginile; dacă `totalResults` > 30000, împarte intervalul în două și reia recursiv.
- `RateLimiter`: cel puțin 3 secunde între cereri, o singură conexiune (cereri secvențiale).
- HTTP 403 → `ArxivForbidden`, fără reîncercări. Alte erori HTTP sau de rețea → `ArxivApiError`, fără reîncercări.
- Erorile API vin ca feed Atom cu o intrare al cărei `id` începe cu `http://arxiv.org/api/errors`; se transformă în `ArxivApiError`.
- Pagină goală înainte de `totalResults` → `ArxivApiError` (intervalul se marchează eșuat și se reia), nu oprire tăcută.
- Toate cererile procesului (API și PDF) trebuie să treacă prin aceeași instanță `RateLimiter`.
- Intrările cu `published` < 2000-01-01 se ignoră.
- `Entry`: `arxiv_id` (fără versiune), `version` (ultima, din link-ul `alternate`), `title`, `published`, `updated`, `primary_category`, `categories`, `pdf_url`.

OAI-PMH nu este implementat: detaliile lui (URL de bază, seturi, formate) nu se află în sursele de adevăr ale proiectului.
