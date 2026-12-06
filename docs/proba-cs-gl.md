# Probă: cs.GL, 20 de PDF-uri (2026-12-06)

Configurație: `data/probe-config.json` = `config.json` cu `categories: ["cs.GL"]` și `per_category_limit: 20` (aceleași căi `CS` și `queue.sqlite`). Rulare ziua, într-o tranșă aprobată pentru probă.

| Verificare | Rezultat |
|---|---|
| Cereri API | 1 pagină (`max_results=100`, descrescător după `submittedDate`) |
| PDF-uri | 20 / 20 `done`, 0 eșuate, 0 `.part` rămase |
| Ordine | de la 2026-09-20 la 2023-09-04 (cele mai noi întâi) |
| Durată | 308 s pentru 20 de PDF-uri: ≈ 15 s per PDF, cum impune `pdf_interval_seconds` |
| Verificare C | toate încep cu `%PDF` și au `%%EOF`; SHA-256 și dimensiunea în `queue.sqlite` |
| Nume | ex. `2311.03292v4 - Data Science from 1963 to 2012.pdf` (ultima versiune) |
| `index.csv` (General Literature) | 100 de rânduri: 20 descărcate, 16 `skipped` peste plafon, 64 cross-list-uri cu altă categorie primară |
| Jurnal | niciun avertisment, nicio eroare, niciun HTTP 403 |
| `serve` de la cap la coadă | UI 200, token de sesiune injectat, POST fără token → 403, `/api/shutdown` oprește worker-ul și serverul |
| XML Task Scheduler | generat (`data/arxivdl-task.xml`), start 22:00, `WakeToRun=true`; neînregistrat, vezi [pornire.md](pornire.md) |

Cu `config.json` normal (toate subcategoriile, plafon 500), `cs.GL` continuă de la articolul 21, fără duplicate.
