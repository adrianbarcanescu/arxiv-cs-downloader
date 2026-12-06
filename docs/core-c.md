# core-c: pdfcheck

DLL C11 compilat cu MinGW-w64 gcc și apelat din Python prin ctypes (`scraper-py/arxivdl/pdfcheck.py`).

## Build

```
python core-c/build.py
```

Produce `build/pdfcheck.dll` și `build/test_pdfcheck.exe` (excluse din Git). Recompilează doar dacă sursele sunt mai noi decât binarele; aplicația compilează automat DLL-ul la pornire dacă lipsește. Flaguri: `-std=c11 -O2 -Wall -Wextra -Werror -static-libgcc`.

## Funcții exportate

| Funcție | Rezultat |
|---|---|
| `int pdfcheck_verify(const wchar_t *path, unsigned char digest[32], long long *size)` | `0` valid, `1` deschidere, `2` citire, `3` antet `%PDF-` lipsă, `4` `%%EOF` lipsă în ultimii 1024 de octeți |
| `int pdfcheck_rename(const wchar_t *src, const wchar_t *dst, unsigned long *win_error)` | `0` sau `5` + cod Win32; `MoveFileExW` cu `MOVEFILE_REPLACE_EXISTING \| MOVEFILE_WRITE_THROUGH` |
| `void pdfcheck_sha256(const unsigned char *data, size_t len, unsigned char digest[32])` | SHA-256 al unui buffer |

Căile sunt UTF-16 (`wchar_t`), deci titlurile cu diacritice funcționează.

## Teste

- `tests/c/test_pdfcheck.c`: vectori SHA-256, verificare, redenumire (rulat de pytest).
- `tests/test_pdfcheck.py`: învelișul ctypes, SHA comparat cu `hashlib`, căi Unicode.
