# arxiv-cs-downloader

Aplicație locală (Windows) pentru descărcarea organizată a PDF-urilor arXiv pe secțiuni și subcategorii.
Proprietar: Adrian (`adrianbarcanescu`). Limba de lucru: română.

## Căi

| Rol | Cale |
|---|---|
| Cod sursă (acest repository) | `D:\Documente\MENIU\Roblox\Roblox First Game\Documentatie\Proiect` |
| Folder-mamă PDF-uri (în afara Git) | `D:\Documente\MENIU\Roblox\Roblox First Game\Documentatie\CS` |
| Remote | `git@github.com:adrianbarcanescu/arxiv-cs-downloader.git` (SSH, branch `main`) |
| Documentație de referință locală | `_referinte\` (exclus din Git prin `.gitignore` și `.git/info/exclude`) |

## Pas 0 (prima sesiune, o singură dată)

1. Creează `.claude/settings.json` cu exact acest conținut (Adrian a aprobat):
```json
{
  "permissions": {
    "allow": [
      "Bash(git status:*)",
      "Bash(git diff:*)",
      "Bash(git log:*)",
      "Bash(git add:*)",
      "Bash(git commit:*)",
      "Bash(git push)"
    ],
    "deny": [
      "Bash(git push --force:*)",
      "Bash(git push -f:*)",
      "Bash(git reset --hard:*)",
      "Bash(git rebase -i:*)",
      "Bash(git branch -D:*)",
      "Bash(git clean:*)"
    ]
  }
}
```
2. Verifică uneltele: `git --version`, `python --version`, `gcc --version`. Dacă lipsește ceva, oprește-te și spune-i lui Adrian ce să instaleze (Python 3, MinGW-w64).
3. Verifică existența folderului `D:\Documente\MENIU\Roblox\Roblox First Game\Documentatie\CS`; creează-l dacă lipsește.
4. Primul commit: `git add . && git commit -m "chore(setup): adauga claude.md, gitignore si setari claude code" && git push`.
5. Continuă cu primul pas nebifat din „Stadiu”.

## Skill-uri, agenți și unelte

ECC este instalat. La instalarea ca plugin, numele au prefixul `ecc:` (ex. `/ecc:plan`, `ecc:tdd-workflow`); la instalarea manuală, fără prefix. Folosește:
- Planificare: comanda `/plan` sau agentul `planner` pentru fiecare modul nou, pe baza secțiunilor din acest fișier.
- TDD: skill-ul `tdd-workflow` + `python-testing` (pytest) pentru `scraper-py`; `cpp-testing` doar ca referință pentru testele C.
- Cod Python: `python-patterns`, agentul `python-reviewer` sau `/python-review` după fiecare modul.
- Cod C: regulile `rules/cpp` aplicate la C11; agentul `cpp-reviewer` sau `/cpp-review` pentru `core-c`.
- Erori și reîncercări: `error-handling` (backoff, oprire la 403).
- Server local: `fastapi-patterns` dacă se alege FastAPI; `security-review` / `/security-scan` înainte de pornire (bind doar pe `127.0.0.1`).
- UI: `accessibility` și `frontend-design-direction` cu paleta fixă de mai jos.
- Verificare: `verification-loop` sau `/quality-gate` înainte de a bifa un pas din „Stadiu”.
- Curățenie: `/refactor-clean` sau agentul `code-simplifier` la finalul unui modul.
- Erori de compilare: agentul `cpp-build-resolver` pentru MinGW.

Dacă sunt instalate și pluginurile superpowers: `superpowers:test-driven-development`, `superpowers:systematic-debugging`, `superpowers:verification-before-completion`.

Nu folosi: `data-scraper-agent`, `deep-research`, `exa-search`, `parallel-execution-optimizer`, `dev-team`, `devfleet`, comenzile `/multi-*`, `/orch-*`, `/loop-start`, `/santa-loop` (agenți paraleli sau bucle autonome care încalcă limita arXiv sau fluxul secvențial); servicii de scraping cu proxy sau browser automatizat (Bright Data, TinyFish etc.); alte surse de documentație decât cele listate. Nu crea branch-uri și PR-uri: se lucrează direct pe `main`.

Hook-uri ECC relevante: `gateguard-fact-force` poate cere fapte concrete înainte de prima editare (răspunde-i, nu-l ocoli); `pre-bash-commit-quality` blochează commit-urile cu mesaj greșit sau cu secrete; `git push reminder` doar avertizează. Nu dezactiva hook-uri.

## Surse de adevăr (exclusive)

arXiv, doar paginile oficiale:
- https://info.arxiv.org/help/api/index.html
- https://info.arxiv.org/help/api/basics.html
- https://info.arxiv.org/help/api/user-manual.html
- https://info.arxiv.org/help/api/tou.html
- https://info.arxiv.org/help/bulk_data.html
- https://info.arxiv.org/help/bulk_data_s3.html
- https://info.arxiv.org/help/robots.html

GitHub, Python, C, JavaScript, PowerShell: doar fișierele din `_referinte\`:
- `GitHub_Git_SSH_extras.tex` (capitole din documentația GitHub furnizată: setup Git, SSH, remote, push/pull, .gitignore, licențe)
- `git-cheat-sheet-education.pdf`
- `PythonNotesForProfessionals.txt`, `CNotesForProfessionals.txt`, `JavaScriptNotesForProfessionals.txt`, `PowerShellNotesForProfessionals.txt`

Condiție de actualitate: nicio sursă sau metodă anterioară anului 2000. Concret: Python 3 (fără construcții Python 2), C11, JavaScript ES2015+, Atom XML, OAI-PMH 2.0.

## Decizii aprobate

1. Metadate: OAI-PMH (set `cs`) sau arXiv API (`export.arxiv.org/api/query`). Interogările API se împart pe intervale `submittedDate` (paginare de cel mult 2000 pe cerere, maxim 30000 pe interogare).
2. PDF-uri (decizie Adrian, 2026-12-06): descărcare directă de pe `export.arxiv.org/pdf/` (gazda dedicată accesului programatic, conform `bulk_data.html`; ales de Adrian în locul `arxiv.org/pdf/`), o singură conexiune, minim 15 secunde între cereri (`Crawl-delay: 15` din `arxiv.org/robots.txt`). Limita de 3 secunde rămâne doar pentru cererile API de metadate. La HTTP 403 oprire imediată, fără reîncercări. Amazon S3 nu se folosește.
3. Filtru temporal: doar articole cu `submittedDate` >= 2000-01-01.
4. Deduplicare: fiecare PDF se salvează o singură dată, în folderul categoriei primare (`arxiv:primary_category`). Cross-list-urile apar doar în `index.csv` din folderul fiecărei subcategorii.
5. Versiuni: doar ultima versiune. Nume fișier: `<id>v<n> - <titlu scurtat>.pdf`, cu calea totală sub 260 de caractere.
6. Subfoldere: numele exact al subcategoriei (ex. `Computational Engineering, Finance, and Science`), create automat în `CS`.
7. Reluare: stare per articol în SQLite (`pending`, `done`, `failed`, `skipped`); scriere `.part` → verificare C → redenumire `.pdf`; la pornire `.part` rămase se șterg; se salvează `resumptionToken` / `start`.
8. Plafon obligatoriu per subcategorie (implicit 500 PDF-uri, setabil în `config.json` și în UI; nu poate fi dezactivat), ordonare de la cele mai noi la cele mai vechi, ca să nu se descarce corpusul complet (`bulk_data.html`). Estimare de timp și spațiu afișată înainte de start.

9. Programare (decizie Adrian, 2026-12-06), ora locală Europe/Bucharest:
   - Noapte: rulare continuă 22:00–06:00 (8 ore), apoi oprire automată.
   - Zi (06:00–22:00): rulare în tranșe de 1 oră; la finalul fiecărei tranșe descărcarea intră în pauză și UI cere aprobarea lui Adrian pentru încă o oră (notificare Windows + dialog în UI). Fără răspuns, rămâne în pauză.
   - Pornire automată la 22:00 prin Windows Task Scheduler (`schtasks`, opțiunea de trezire a calculatorului); fereastra, durata tranșei și ora de start sunt setabile în `config.json`.
   - Rezistență la întreruperi: starea se salvează în SQLite (tranzacție) după fiecare PDF și după fiecare pagină de metadate; la orice pornire, inclusiv după crash sau oprirea curentului, programul continuă exact de unde a rămas, fără duplicate și fără a relua de la capăt. Un singur proces activ (fișier de blocare), ca să nu ruleze două instanțe simultan.
   - Contorul de timp al tranșei și plafoanele per subcategorie se păstrează între sesiuni.
   - Mod continuu (decizie Adrian, 2026-12-06): buton în UI care rulează zi și noapte, fără aprobări orare, până la apăsarea „Pauză”; starea se păstrează între sesiuni. Ritmul arXiv (15 s per PDF, 3 s per cerere API, oprire la 403) rămâne neschimbat. Instanța pornită de Task Scheduler se oprește tot la 06:00.

## Arhitectură

```
core-c/        pdfcheck: antet %PDF, marcaj %%EOF, SHA-256, redenumire atomică (DLL, MinGW-w64 gcc, apelat prin ctypes)
scraper-py/    harvester, queue (SQLite), downloader, organizer, server local
ui/            HTML, CSS, JS
docs/          câte o secțiune per modul
tests/         pytest (Python) și teste C
config.json    căi locale, exclus din Git
```

Subcategorii CS (cod → folder):
cs.AI Artificial Intelligence; cs.CL Computation and Language; cs.CC Computational Complexity; cs.CE Computational Engineering, Finance, and Science; cs.CG Computational Geometry; cs.GT Computer Science and Game Theory; cs.CV Computer Vision and Pattern Recognition; cs.CY Computers and Society; cs.CR Cryptography and Security; cs.DS Data Structures and Algorithms; cs.DB Databases; cs.DL Digital Libraries; cs.DM Discrete Mathematics; cs.DC Distributed, Parallel, and Cluster Computing; cs.ET Emerging Technologies; cs.FL Formal Languages and Automata Theory; cs.GL General Literature; cs.GR Graphics; cs.AR Hardware Architecture; cs.HC Human-Computer Interaction; cs.IR Information Retrieval; cs.IT Information Theory; cs.LO Logic in Computer Science; cs.LG Machine Learning; cs.MS Mathematical Software; cs.MA Multiagent Systems; cs.MM Multimedia; cs.NI Networking and Internet Architecture; cs.NE Neural and Evolutionary Computing; cs.NA Numerical Analysis; cs.OS Operating Systems; cs.OH Other Computer Science; cs.PF Performance; cs.PL Programming Languages; cs.RO Robotics; cs.SI Social and Information Networks; cs.SE Software Engineering; cs.SD Sound; cs.SC Symbolic Computation; cs.SY Systems and Control.

## Interfață

Paletă exclusivă:
- `#1B262C` rgb(27, 38, 44): fundal
- `#0F4C75` rgb(15, 76, 117): panouri
- `#3282B8` rgb(50, 130, 184): butoane, borduri, bare de progres (nu text mic)
- `#BBE1FA` rgb(187, 225, 250): text

Stările (succes, eroare, pauză) se marchează prin text și simboluri, nu prin culori din afara paletei.

## Reguli de cod

- Module clare, separate; fără comentarii decorative, notații inutile sau elemente estetice redundante.
- Nu scrie cod de scraping care ocolește limitele arXiv.

## Flux Git (obligatoriu, automat)

Adrian a aprobat permanent sincronizarea automată. Rulează fără să ceri confirmare, după fiecare dintre:
- ~50 de linii de cod noi;
- fiecare secțiune sau modul nou creat;
- fiecare modificare adusă codului existent.

Secvența, exact în această ordine, într-o singură comandă:
```
git add . && git commit -m "<tip>(<modul>): <descriere>" && git push
```
Fără `git pull`. Dacă `push` este respins (remote mai nou), oprește-te și raportează lui Adrian.

Reguli:
- Commit-uri mici. Mesaj în format Conventional Commits (cerut de hook-ul ECC `pre-bash-commit-quality`): tip `feat|fix|docs|refactor|test|chore|build|perf`, scope = modulul, descriere cu literă mică, fără punct final. Ex.: `feat(harvester): interogare oai-pmh pe setul cs`.
- Rulează testele relevante înainte de commit când există; dacă eșuează, commit-ul se face oricum, cu sufixul ` [wip: teste esuate]` la finalul descrierii.
- Niciodată `git push --force`, `git reset --hard`, rescrierea istoricului sau ștergerea branch-urilor.
- La eroare de `push` sau de autentificare: oprește-te și raportează lui Adrian, fără forțare.
- `git add .` adaugă tot ce nu e ignorat. Nu se urcă niciodată: `_referinte/`, `config.json`, baze SQLite, PDF-uri, fișiere `.part`, binare compilate; acestea sunt în `.gitignore` și `.git/info/exclude`. Verifică `.gitignore` înainte de orice fișier nou de acest tip.
- Când un pas se încheie, actualizează secțiunea „Stadiu” din acest fișier și include-o în commit.

## Stadiu

- [x] Etapele 0–2: plan aprobat
- [x] SSH configurat, repository clonat în `Proiect`
- [x] Pas 0: setări Claude Code, verificare unelte, primul commit
- [x] Structura de foldere și `config.json`
- [x] `scraper-py`: client arXiv (API; OAI-PMH nu, lipsește din surse)
- [x] `core-c`: pdfcheck
- [x] queue, downloader, organizer
- [x] programator: fereastra de noapte 22:00–06:00, tranșe orare ziua cu aprobare, Task Scheduler, blocare instanță unică
- [x] server local și `ui`
- [x] teste; probă pe `cs.GL` cu 20 de PDF-uri (vezi `docs/proba-cs-gl.md`)
- [x] arhivă de distribuție: GitHub Release `v1.0.0`, instalare cu `install.cmd` (vezi `docs/distributie.md`)
- [ ] repository pregătit pentru contribuitori externi: README în engleză (scop, capturi UI, instalare Windows, respectarea regulilor arXiv), CONTRIBUTING.md, șabloane de issue și PR în `.github/`, GitHub Actions care rulează testele la fiecare PR, issue-uri reale etichetate `good first issue`, descriere și topics pe repository. Când apar PR-uri externe pe `main`, secvența Git devine `git pull --rebase && git add . && git commit -m "..." && git push` (altfel push-ul e respins).
