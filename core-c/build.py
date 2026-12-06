import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIR = ROOT / "core-c"
BUILD_DIR = ROOT / "build"
FLAGS = ["-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-static-libgcc"]


class BuildError(RuntimeError):
    pass


def _compile(arguments):
    gcc = shutil.which("gcc")
    if gcc is None:
        raise BuildError("gcc (MinGW-w64) lipseste din PATH")
    result = subprocess.run([gcc, *arguments], capture_output=True, text=True)
    if result.returncode != 0:
        raise BuildError(result.stderr)


def _stale(target, sources):
    if not target.exists():
        return True
    built_at = target.stat().st_mtime
    return any(path.stat().st_mtime > built_at for path in sources)


def build():
    BUILD_DIR.mkdir(exist_ok=True)
    dll = BUILD_DIR / "pdfcheck.dll"
    test = BUILD_DIR / "test_pdfcheck.exe"
    source = SOURCE_DIR / "pdfcheck.c"
    header = SOURCE_DIR / "pdfcheck.h"
    test_source = ROOT / "tests" / "c" / "test_pdfcheck.c"
    if _stale(dll, [source, header]):
        _compile([*FLAGS, "-shared", "-o", str(dll), str(source)])
    if _stale(test, [source, header, test_source]):
        _compile(
            [*FLAGS, f"-I{SOURCE_DIR}", "-o", str(test), str(test_source), str(source)]
        )
    return {"dll": dll, "test": test}


if __name__ == "__main__":
    try:
        paths = build()
    except BuildError as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
    print(paths["dll"])
