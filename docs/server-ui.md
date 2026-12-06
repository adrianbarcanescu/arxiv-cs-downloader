# Server local și UI

`python -m arxivdl serve` pornește worker-ul și serverul la `http://127.0.0.1:8765/` (`server_port` din `config.json`) și deschide browserul. Dacă rulează deja o instanță, se deschide doar UI-ul ei.

## Securitate

- Ascultă doar pe `127.0.0.1` (impus și de validarea config-ului).
- `Host` trebuie să fie `127.0.0.1:<port>` sau `localhost:<port>` (protecție la DNS rebinding).
- Orice POST cere `Content-Type: application/json`, header-ul `X-Arxivdl` cu tokenul de sesiune și, dacă există, `Origin` local. Tokenul (`secrets.token_urlsafe(32)`) se generează la fiecare pornire și se injectează în pagina servită. Un site străin nu îl poate citi și nici nu poate trimite header-ul fără un preflight CORS, pe care serverul nu îl acceptă. Alți utilizatori locali nu au tokenul.
- Socket-urile clientului au timeout de 10 s, deci o conexiune blocată nu ține un fir ocupat la nesfârșit.
- Fișiere statice doar dintr-o listă fixă (`/`, `/ui/app.js`, `/ui/style.css`); orice altă cale → 404.
- Antete: `Content-Security-Policy` fără scripturi sau stiluri inline, `X-Frame-Options: DENY`, `nosniff`, `no-store`; corpul cererii ≤ 4 KB.

## API

| Metodă | Cale | Efect |
|---|---|---|
| GET | `/api/status` | starea completă (mod, tranșă, blocare, estimare, subcategorii) |
| POST | `/api/approve` | pornește o tranșă de zi (`tranche_minutes`) |
| POST | `/api/pause` | încheie tranșa curentă și oprește modul continuu |
| POST | `/api/continuous` | mod continuu: descarcă zi și noapte, fără aprobări, până la `/api/pause` |
| POST | `/api/limit` `{"value": n}` | salvează plafonul în `config.json` (atomic) și îl aplică imediat |
| POST | `/api/retry-failed` | repune PDF-urile eșuate în coadă, în limita plafonului |
| POST | `/api/clear-block` | ridică blocarea după HTTP 403 (manual) |
| POST | `/api/shutdown` | oprește worker-ul și serverul |

## UI

- Paleta exclusivă: fundal `#1B262C`, panouri `#0F4C75`, borduri/butoane/bare `#3282B8`, text `#BBE1FA`. Textul de pe butoane stă pe fundal închis (contrast ≥ 4.5:1); `#3282B8` apare doar în borduri, bare de progres și separatoare.
- Stările se arată prin text și simboluri: ▶ rulează, ⏸ pauză, ✔ complet, ✖ eroare, ■ oprit.
- Starea se actualizează la 5 s într-o regiune `aria-live`; dialogul de aprobare (`<dialog>` modal, Escape = „Nu”) apare la finalul fiecărei tranșe de zi.
- Navigare completă din tastatură, focus vizibil, ținte ≥ 24 px, tabel cu antete `scope`.
