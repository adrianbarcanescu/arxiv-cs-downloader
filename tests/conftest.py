import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core-c"))

import build  # noqa: E402

from arxivdl.pdfcheck import PdfCheck  # noqa: E402


@pytest.fixture(scope="session")
def built():
    return build.build()


@pytest.fixture(scope="session")
def checker(built):
    return PdfCheck(built["dll"])
