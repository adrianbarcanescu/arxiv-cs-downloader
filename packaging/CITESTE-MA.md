# arxiv-cs-downloader

Descarcă PDF-uri din secțiunea Computer Science (cs) a arXiv și le organizează într-un folder per subcategorie (de exemplu `Machine Learning`, `Robotics`), de la cele mai noi la cele mai vechi. Rulează local, pe Windows, cu o interfață în browser.

## Cerințe

- Windows 10 sau 11, 64 de biți, conexiune la internet.
- Python 3.10+ pe 64 de biți. Dacă lipsește, instalarea îl poate instala singură prin `winget`, după ce confirmi.
- Spațiu pe disc: în medie aproximativ 2 MB per PDF. Cu plafonul implicit de 500 de PDF-uri pentru fiecare dintre cele 40 de subcategorii rezultă cel mult aproximativ 40 GB. Interfața afișează estimarea exactă.

## Instalare (o singură comandă)

1. Dezarhivează arhiva într-un folder cu cale scurtă, de exemplu `C:\arxiv-cs-downloader`.
2. Fă dublu-clic pe `install.cmd`. Din terminal: `.\install.cmd`.
   Dacă Windows afișează „Windows protected your PC”, alege **More info → Run anyway**, pentru că fișierul vine de pe internet.

Instalarea:
1. găsește Python sau îl instalează (`winget`, doar pentru utilizatorul tău);
2. te întreabă în ce folder să salveze PDF-urile (Enter = folderul `PDF` de lângă `install.cmd`);
3. verifică configurația și verificatorul de PDF-uri (`build\pdfcheck.dll`, deja compilat, deci nu ai nevoie de compilator);
4. te întreabă dacă activează rularea automată în fiecare noapte la 22:00 (Task Scheduler);
5. pornește aplicația în browser, la `http://127.0.0.1:8765/`.

Data viitoare pornești aplicația cu dublu-clic pe `porneste.cmd`, creat de instalare. Poți rula `install.cmd` din nou oricând: păstrează `config.json` și datele.

## Cum funcționează

- **Noaptea (22:00–06:00):** rulează continuu, apoi se oprește singură.
- **Ziua:** descarcă doar în tranșe de o oră, pornite din interfață. La finalul fiecărei tranșe primești o notificare și un dialog: continui încă o oră sau rămâi în pauză. Dacă nu răspunzi, rămâne în pauză.
- **Mod continuu:** butonul **⏩ Rulează continuu până la oprire** descarcă zi și noapte, fără aprobări, până apeși **⏸ Pauză**.
- **Ritm:** o cerere de metadate la cel puțin 3 s și un PDF la cel puțin 15 s, conform regulilor arXiv. Dacă arXiv răspunde HTTP 403, descărcarea se oprește imediat până deblochezi manual din interfață.
- **Plafon:** implicit 500 de PDF-uri per subcategorie. Îl modifici din interfață; nu poate fi dezactivat.
- **Reluare:** după oprire, închidere sau pană de curent, continuă exact de unde a rămas, fără duplicate.
- **Duplicate:** fiecare articol se salvează o singură dată, în folderul categoriei lui principale. `index.csv` din fiecare folder listează și articolele din alte categorii.

## Unde găsești rezultatele

| Ce | Unde |
|---|---|
| PDF-uri | `<folder PDF>\<subcategorie>\<id>v<n> - <titlu>.pdf` |
| Index per subcategorie | `<folder PDF>\<subcategorie>\index.csv` |
| Setări | `config.json` (subcategorii: lista `categories`, goală = toate cele 40) |
| Coadă, stare, jurnal | `data\queue.sqlite`, `data\arxivdl.log` |

## Rularea automată la 22:00

- Pornește doar cât ești autentificat în Windows. Calculatorul poate fi în sleep, dar nu oprit.
- Trezirea din sleep cere temporizatoarele de trezire permise: **Panou de control → Opțiuni de alimentare → Modificare setări plan → Setări avansate → Sleep → Allow wake timers → Enable**.
- Verificare: `schtasks /query /tn "arxiv-cs-downloader"`.
- Dezactivare: `schtasks /change /tn "arxiv-cs-downloader" /disable`.
- Ștergere: `schtasks /delete /tn "arxiv-cs-downloader" /f`.

## Probleme

| Simptom | Ce faci |
|---|---|
| „Oprit: HTTP 403 de la arXiv” | Nu reporni imediat. Așteaptă, apoi apasă **Ridică blocarea** în interfață. |
| Pagina nu se deschide | Rulează `porneste.cmd`. Dacă rulează deja, se deschide doar interfața. |
| „Worker oprit” | Citește `data\arxivdl.log`. |
| Sarcina nu se creează | Rulează `install.cmd` ca administrator. |

## Dezinstalare

1. Oprește aplicația din interfață (**■ Oprește aplicația**).
2. Rulează `schtasks /delete /tn "arxiv-cs-downloader" /f`, dacă ai activat rularea automată.
3. Șterge folderul. PDF-urile rămân în folderul ales, dacă e în altă parte.

Folosirea arXiv se supune condițiilor din https://info.arxiv.org/help/api/tou.html.
