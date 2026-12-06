# Pornire și Task Scheduler

Toate comenzile se rulează în PowerShell, din folderul proiectului:

```
cd "D:\Documente\MENIU\Roblox\Roblox First Game\Documentatie\Proiect\scraper-py"
```

## 1. Cerințe (verificate pe acest calculator)

- Python 3 (`C:\Python314\python.exe` și `pythonw.exe`), doar biblioteca standard.
- MinGW-w64 `gcc` în `PATH` (pentru DLL-ul de verificare; se compilează automat la prima pornire).
- `config.json` în rădăcina proiectului (copiat din `config.example.json`). Implicit: toate cele 40 de subcategorii `cs.*`, plafon 500, noapte 22:00–06:00, tranșe de 60 de minute.

## 2. Pornire manuală (cu interfață)

```
python -m arxivdl serve
```

- Se deschide browserul la `http://127.0.0.1:8765/`.
- Fără fereastră de consolă: `pythonw -m arxivdl serve`.
- Ziua nu se descarcă nimic până nu apeși **▶ Pornește o tranșă de o oră**. La finalul orei primești o notificare Windows și un dialog: **Da, încă o oră** sau **Nu, rămâi în pauză**. Fără răspuns, rămâne în pauză.
- **⏩ Rulează continuu până la oprire**: descarcă zi și noapte, fără aprobări orare, până apeși **⏸ Pauză**. Rămâne activ și după repornire.
- Între 22:00 și 06:00 rulează continuu, fără aprobare.
- Oprire: butonul **■ Oprește aplicația** sau `Ctrl+C` în consolă. La următoarea pornire continuă exact de unde a rămas.
- Dacă aplicația rulează deja, o a doua comandă `serve` doar deschide interfața existentă.

Fără interfață: `python -m arxivdl run` (doar worker-ul; ziua are nevoie de o tranșă aprobată din UI).

## 3. Sarcina din Task Scheduler (pornire automată la 22:00)

### 3.1 Generează XML-ul

```
python -m arxivdl task-xml
```

Scrie `data\arxivdl-task.xml` (calea completă apare în consolă). Sarcina rulează zilnic la `night_start` (22:00): `pythonw.exe -m arxivdl serve --exit-at-night-end --no-browser --config "...\config.json"`. Are opțiunea de trezire a calculatorului (`WakeToRun`), pornește și cu întârziere dacă la 22:00 calculatorul era oprit (`StartWhenAvailable`), nu pornește a doua instanță (`IgnoreNew`) și se oprește forțat după 9 ore. Aplicația se închide singură la 06:00; dacă e pornită ziua cu această opțiune, se închide imediat.

### 3.2 Înregistrează sarcina

```
schtasks /create /tn "arxiv-cs-downloader" /xml "D:\Documente\MENIU\Roblox\Roblox First Game\Documentatie\Proiect\data\arxivdl-task.xml"
```

Dacă apare „Access is denied”, rulează aceeași comandă într-un PowerShell deschis ca administrator. Sarcina rulează doar cât ești autentificat în Windows (`InteractiveToken`), ca să poată afișa notificări și interfața.

### 3.3 Verifică

```
schtasks /query /tn "arxiv-cs-downloader" /v /fo list
powercfg /waketimers
```

Prima comandă trebuie să arate „Next Run Time” la 22:00; a doua listează temporizatoarele de trezire active (sarcina apare după ce calculatorul intră în sleep).

### 3.4 Trezirea din sleep

Calculatorul trebuie să fie în **sleep** (nu oprit, nu hibernat cu temporizatoarele dezactivate). Pe acest calculator, trezirea e permisă pe priză și dezactivată pe baterie. Pentru a o permite și pe baterie:

```
powercfg /setdcvalueindex SCHEME_CURRENT SUB_SLEEP RTCWAKE 1
powercfg /setactive SCHEME_CURRENT
```

Verificare: `powercfg /query SCHEME_CURRENT SUB_SLEEP RTCWAKE` → „Current AC/DC Power Setting Index: 0x00000001”.

### 3.5 Modificare și ștergere

- Altă oră de start: schimbă `night_start`/`night_end` în `config.json`, rulează din nou `python -m arxivdl task-xml`, apoi aceeași comandă `schtasks /create ...` cu `/f` la final (suprascrie sarcina).
- Dezactivare temporară: `schtasks /change /tn "arxiv-cs-downloader" /disable` (`/enable` pentru reactivare).
- Ștergere: `schtasks /delete /tn "arxiv-cs-downloader" /f`.

## 4. Unde găsești rezultatele

| Ce | Unde |
|---|---|
| PDF-uri | `Documentatie\CS\<nume subcategorie>\<id>v<n> - <titlu>.pdf` |
| Index per subcategorie (inclusiv cross-list-uri) | `Documentatie\CS\<nume subcategorie>\index.csv` |
| Coada și starea | `Proiect\data\queue.sqlite` |
| Jurnal | `Proiect\data\arxivdl.log` |

## 5. Probleme

| Simptom | Ce faci |
|---|---|
| „✖ Oprit: HTTP 403 de la arXiv” | Nu reporni imediat. Așteaptă (sau contactează administratorii arXiv), apoi **Ridică blocarea** în UI. |
| Cod de ieșire 2 | `config.json` invalid; mesajul spune cheia greșită. |
| Cod de ieșire 3 | Rulează deja o instanță. |
| „Worker oprit” în UI | Vezi `data\arxivdl.log`, corectează cauza, repornește. |
| PDF-uri „✖ eșuate” | **↻ Reîncearcă PDF-urile eșuate** (în limita plafonului). |
