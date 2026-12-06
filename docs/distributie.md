# Distribuție (arhivă pentru alte calculatoare)

Arhiva se publică ca fișier al unui GitHub Release, nu în Git: conține `build/pdfcheck.dll` (binar compilat, exclus din Git).

## Ce conține arhiva

`arxiv-cs-downloader-X.Y.Z.zip`, cu folderul `arxiv-cs-downloader-X.Y.Z/`:

| Fișier | Sursă |
|---|---|
| `install.cmd` | `packaging/install.cmd`: singura comandă pe care o rulează utilizatorul |
| `packaging/install.ps1` | instalarea (PowerShell 5.1, inclus în Windows) |
| `CITESTE-MA.md` | `packaging/CITESTE-MA.md`: instrucțiuni pentru utilizator |
| `build/pdfcheck.dll` | compilat local (MinGW-w64, x86-64, depinde doar de UCRT din Windows 10/11) |
| `scraper-py/arxivdl/`, `ui/`, `core-c/`, `LICENSE` | fișierele urmărite de Git |

Nu conține: `config.json`, `data/`, PDF-uri, `_referinte/`, `CLAUDE.md`, teste. `install.ps1` generează un `config.json` nou, cu căi relative la folderul dezarhivat (PDF-uri implicit în `PDF\`), și `porneste.cmd` cu calea Python-ului găsit.

## Construire și publicare

```
python packaging\build_release.py 1.0.0
gh release create v1.0.0 dist\arxiv-cs-downloader-1.0.0.zip --title "arxiv-cs-downloader 1.0.0" --notes-file packaging\CITESTE-MA.md
```

`build_release.py` refuză dacă fișierele incluse au modificări necomise, recompilează DLL-ul doar dacă sursele C sunt mai noi, rulează testele C și afișează SHA-256 al arhivei. Instalarea ta locală (`config.json`, `data/`, `CS/`) nu este atinsă.

## Opțiuni `install.ps1`

`-PdfRoot <cale>`, `-Task Ask|Yes|No`, `-Start Ask|Yes|No`, `-TaskName <nume>`, `-Unattended` (fără întrebări: folder implicit, fără sarcină, fără pornire, fără instalare de Python).
