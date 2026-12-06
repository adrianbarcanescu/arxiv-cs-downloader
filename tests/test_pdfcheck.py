import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core-c"))

import build  # noqa: E402

from arxivdl.pdfcheck import PdfCheck, PdfCheckError  # noqa: E402

VALID = b"%PDF-1.7\n" + b"x" * 200000 + b"\n%%EOF\n"


@pytest.fixture(scope="session")
def built():
    return build.build()


@pytest.fixture(scope="session")
def checker(built):
    return PdfCheck(built["dll"])


def test_c_unit_tests_pass(built, tmp_path):
    result = subprocess.run(
        [str(built["test"])], cwd=tmp_path, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert "OK" in result.stdout


def test_verify_valid_pdf_returns_sha_and_size(checker, tmp_path):
    path = tmp_path / "a.part"
    path.write_bytes(VALID)
    result = checker.verify(path)
    assert result.ok
    assert result.sha256 == hashlib.sha256(VALID).hexdigest()
    assert result.size == len(VALID)


def test_verify_html_is_rejected(checker, tmp_path):
    path = tmp_path / "a.part"
    path.write_bytes(b"<!DOCTYPE html><html></html>")
    result = checker.verify(path)
    assert not result.ok
    assert result.reason == "antet %PDF lipsa"


def test_verify_truncated_is_rejected(checker, tmp_path):
    path = tmp_path / "a.part"
    path.write_bytes(VALID[:-7])
    assert checker.verify(path).reason == "marcaj %%EOF lipsa"


def test_verify_eof_far_from_end_is_rejected(checker, tmp_path):
    path = tmp_path / "a.part"
    path.write_bytes(b"%PDF-1.4\n%%EOF\n" + b"y" * 5000)
    assert not checker.verify(path).ok


def test_verify_missing_file(checker, tmp_path):
    assert checker.verify(tmp_path / "absent.part").reason == "fisier inaccesibil"


def test_verify_unicode_path(checker, tmp_path):
    path = tmp_path / "Știință ăîșț — π.part"
    path.write_bytes(VALID)
    assert checker.verify(path).ok


def test_rename_replaces_target(checker, tmp_path):
    src = tmp_path / "x.part"
    dst = tmp_path / "Ĝ x.pdf"
    src.write_bytes(VALID)
    dst.write_bytes(b"old")
    checker.rename(src, dst)
    assert not src.exists()
    assert dst.read_bytes() == VALID


def test_rename_missing_source_raises(checker, tmp_path):
    with pytest.raises(PdfCheckError):
        checker.rename(tmp_path / "absent.part", tmp_path / "b.pdf")


def test_sha256_matches_hashlib(checker):
    data = bytes(range(256)) * 300
    assert checker.sha256(data) == hashlib.sha256(data).hexdigest()


def test_rename_error_includes_win32_code(checker, tmp_path):
    with pytest.raises(PdfCheckError, match="Win32 2"):
        checker.rename(tmp_path / "absent.part", tmp_path / "b.pdf")


def test_path_with_nul_is_rejected(checker, tmp_path):
    with pytest.raises(PdfCheckError):
        checker.verify(str(tmp_path / "a") + "\0b.part")


def test_sha256_accepts_bytearray(checker):
    assert checker.sha256(bytearray(b"abc")) == hashlib.sha256(b"abc").hexdigest()
