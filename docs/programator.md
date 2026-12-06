# Programator

Ora locală a sistemului (fusul orar Windows: GTB Standard Time = Europe/Bucharest).

## Ferestre

| Interval (implicit) | Comportament |
|---|---|
| Noapte 22:00–06:00 (`night_start`, `night_end`) | rulare continuă; la 06:00 descărcarea se oprește automat. Pornită de Task Scheduler (`--exit-at-night-end`), aplicația se și închide. |
| Zi 06:00–22:00 | rulează doar într-o tranșă aprobată de `tranche_minutes` (60). La final: pauză, notificare Windows și dialog în UI. Fără răspuns, rămâne în pauză. |

- Prima tranșă de zi pornește din UI („Pornește o tranșă”). Ziua nu se descarcă nimic fără aprobare.
- Mod continuu („⏩ Rulează continuu până la oprire”, și în dialogul de la finalul tranșei): zi și noapte, fără aprobări și fără notificări, până la „⏸ Pauză”. Se salvează în SQLite (`settings.continuous`), deci supraviețuiește repornirii. Pauza oprește modul continuu; noaptea continuă oricum în fereastra 22:00–06:00. Instanța pornită de Task Scheduler (`--exit-at-night-end`) se oprește tot la 06:00; modul continuu rămâne activ pentru următoarea pornire.
- Contorul tranșei (`settings.tranche`: `active`, `used_seconds`, `awaiting_approval`) e salvat în SQLite la fiecare pas, deci o repornire continuă cu timpul rămas.
- La începutul ferestrei de noapte, tranșa de zi activă se închide.
- Notificarea: balon Windows prin PowerShell (`System.Windows.Forms.NotifyIcon`). Textul trece prin variabile de mediu, nu prin linia de comandă.

## Componente

| Modul | Rol |
|---|---|
| `scheduler.py` | `Scheduler.decide(now)` → `Decision(mode, allowed, remaining_seconds, awaiting_approval)`; `approve()`, `pause()`, `account(secunde)` |
| `runner.py` | bucla: `run_once()` = decizie + un pas al worker-ului; pauze întrerupte de `stop()`; backoff 60 s → 30 min la erori tranzitorii |
| `lock.py` | `InstanceLock` pe `data/arxivdl.lock` (`msvcrt.locking`); a doua instanță primește `AlreadyRunning`; Windows eliberează blocarea și după crash |
| `app.py` | leagă componentele; firul worker-ului are propria conexiune SQLite; limitatorii pornesc de la ultima cerere salvată (`last_request_at`, `last_pdf_at`); compilează DLL-ul dacă lipsește |
| `taskxml.py` | XML pentru `schtasks /create /xml` |

## Rezistență la întreruperi

- Starea (coadă, harvester, tranșă, ultima cerere) se salvează în SQLite (WAL, `synchronous=FULL`), în tranzacții, după fiecare PDF și fiecare pagină de metadate.
- La pornire: fișierele `.part` se șterg, plafonul se reaplică, `index.csv` se rescrie, iar subcategoriile cu recoltare suspendată se reiau.
- Un PDF deja redenumit, dar nemarcat în bază (crash între pași), se recunoaște după verificarea C, fără o nouă cerere.

## Linie de comandă

```
python -m arxivdl serve [--config CALE] [--exit-at-night-end] [--no-browser]
python -m arxivdl run   [--config CALE] [--exit-at-night-end]
python -m arxivdl task-xml [--config CALE] [--output FIȘIER]
```

Se rulează din `scraper-py` (sau cu `scraper-py` în `PYTHONPATH`). Jurnal: `data/arxivdl.log`. Coduri de ieșire: `2` config invalid, `3` altă instanță rulează deja.

Pașii de activare a sarcinii din Task Scheduler sunt în [pornire.md](pornire.md).
