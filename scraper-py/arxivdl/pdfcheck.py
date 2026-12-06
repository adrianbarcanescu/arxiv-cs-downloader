import ctypes
from pathlib import Path
from typing import NamedTuple

DEFAULT_DLL = Path(__file__).resolve().parents[2] / "build" / "pdfcheck.dll"

REASONS = {
    1: "fisier inaccesibil",
    2: "eroare la citire",
    3: "antet %PDF lipsa",
    4: "marcaj %%EOF lipsa",
}


class PdfCheckError(RuntimeError):
    pass


class CheckResult(NamedTuple):
    ok: bool
    reason: str
    sha256: str
    size: int


class PdfCheck:
    def __init__(self, dll_path=DEFAULT_DLL):
        path = Path(dll_path)
        if not path.is_file():
            raise PdfCheckError(f"{path} lipseste; ruleaza: python core-c/build.py")
        self.lib = ctypes.CDLL(str(path))
        self.lib.pdfcheck_verify.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_longlong),
        ]
        self.lib.pdfcheck_verify.restype = ctypes.c_int
        self.lib.pdfcheck_rename.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
        self.lib.pdfcheck_rename.restype = ctypes.c_int
        self.lib.pdfcheck_sha256.argtypes = [
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.c_char_p,
        ]
        self.lib.pdfcheck_sha256.restype = None

    def verify(self, path):
        digest = ctypes.create_string_buffer(32)
        size = ctypes.c_longlong(0)
        code = self.lib.pdfcheck_verify(str(path), digest, ctypes.byref(size))
        if code == 0:
            return CheckResult(True, "", digest.raw.hex(), size.value)
        sha = digest.raw.hex() if code in (3, 4) else ""
        return CheckResult(False, REASONS.get(code, f"cod {code}"), sha, size.value)

    def rename(self, source, target):
        if self.lib.pdfcheck_rename(str(source), str(target)) != 0:
            raise PdfCheckError(f"redenumire esuata: {source} -> {target}")

    def sha256(self, data):
        digest = ctypes.create_string_buffer(32)
        self.lib.pdfcheck_sha256(data, len(data), digest)
        return digest.raw.hex()
