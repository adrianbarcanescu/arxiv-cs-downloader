import argparse
import hashlib
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
NAME = "arxiv-cs-downloader"
TRACKED = ["scraper-py/arxivdl", "ui", "core-c", "LICENSE"]
EXTRA = {
    "build/pdfcheck.dll": "build/pdfcheck.dll",
    "packaging/install.cmd": "install.cmd",
    "packaging/install.ps1": "packaging/install.ps1",
    "packaging/setup_config.py": "packaging/setup_config.py",
    "packaging/CITESTE-MA.md": "CITESTE-MA.md",
}
ASCII_ONLY = ["packaging/install.cmd", "packaging/install.ps1"]


class ReleaseError(RuntimeError):
    pass


def git(*arguments):
    result = subprocess.run(
        ["git", *arguments], cwd=ROOT, capture_output=True, text=True, encoding="utf-8"
    )
    if result.returncode != 0:
        raise ReleaseError(result.stderr.strip())
    return result.stdout


def build_dll():
    sys.path.insert(0, str(ROOT / "core-c"))
    import build

    paths = build.build()
    result = subprocess.run([str(paths["test"])], capture_output=True, text=True)
    if result.returncode != 0:
        raise ReleaseError(f"testele C au esuat:\n{result.stdout}{result.stderr}")


def tracked_files():
    names = git("ls-files", "-z", "--", *TRACKED).split("\0")
    return [name for name in names if name and "__pycache__" not in name]


def check_ascii():
    for name in ASCII_ONLY:
        if not (ROOT / name).read_bytes().isascii():
            raise ReleaseError(f"{name} trebuie sa fie ASCII (PowerShell 5.1 si cmd)")


def make_zip(version):
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ReleaseError("versiune in format X.Y.Z")
    if git("status", "--porcelain", "--", *TRACKED, "packaging").strip():
        raise ReleaseError("exista modificari necomise in fisierele incluse")
    check_ascii()
    build_dll()
    prefix = f"{NAME}-{version}"
    DIST.mkdir(exist_ok=True)
    target = DIST / f"{prefix}.zip"
    entries = {name: name for name in tracked_files()}
    entries.update(EXTRA)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for source, inside in sorted(entries.items(), key=lambda item: item[1]):
            path = ROOT / source
            if not path.is_file():
                raise ReleaseError(f"lipseste {source}")
            archive.write(path, f"{prefix}/{inside}")
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    return target, digest, len(entries)


def main(argv=None):
    parser = argparse.ArgumentParser(description="arhiva de distributie in dist/")
    parser.add_argument("version")
    args = parser.parse_args(argv)
    try:
        target, digest, count = make_zip(args.version)
    except ReleaseError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"{target}\n{count} fisiere\nSHA-256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
