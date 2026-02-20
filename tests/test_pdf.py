"""Tests for PDF conversion."""

import subprocess
import unittest.mock as mock

import pytest

import wordforge
from tests.helpers.docx_builder import make_docx
from wordforge.exceptions import PdfError
from wordforge.pdf.base import PdfConverter
from wordforge.pdf.libreoffice import LibreOfficeConverter


# ── Custom backend ─────────────────────────────────────────────────────────────

class _FakePdfConverter(PdfConverter):
    """Test double that returns a fixed PDF-magic-bytes blob."""

    called_with: bytes | None = None

    def convert(self, docx_bytes: bytes) -> bytes:
        _FakePdfConverter.called_with = docx_bytes
        return b"%PDF-1.4 fake"


# ── Tests ─────────────────────────────────────────────────────────────────────

def test_custom_backend_called():
    """wordforge.to_pdf() calls the custom backend's convert()."""
    docx = make_docx(["test"])
    result = wordforge.to_pdf(docx, backend=_FakePdfConverter())
    assert result.startswith(b"%PDF")
    assert _FakePdfConverter.called_with == docx


def test_pdf_output_starts_with_pdf_magic_bytes():
    """The fake backend returns bytes starting with %PDF."""
    docx = make_docx(["test"])
    result = wordforge.to_pdf(docx, backend=_FakePdfConverter())
    assert result[:4] == b"%PDF"


def test_libreoffice_not_found_raises_pdf_error():
    """Missing LibreOffice executable raises PdfError."""
    converter = LibreOfficeConverter(executable="nonexistent_soffice_xyz")
    docx = make_docx(["test"])
    with pytest.raises(PdfError) as exc_info:
        converter.convert(docx)
    assert exc_info.value.returncode is None


def test_libreoffice_timeout_raises_pdf_error():
    """LibreOffice subprocess timeout raises PdfError."""
    with mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired("soffice", 1)):
        converter = LibreOfficeConverter(timeout=1)
        docx = make_docx(["test"])
        with pytest.raises(PdfError, match="timed out"):
            converter.convert(docx)


def test_libreoffice_nonzero_exit_raises_pdf_error():
    """LibreOffice non-zero exit raises PdfError with returncode."""
    with mock.patch(
        "subprocess.run",
        side_effect=subprocess.CalledProcessError(1, "soffice", stderr=b"error message"),
    ):
        converter = LibreOfficeConverter()
        docx = make_docx(["test"])
        with pytest.raises(PdfError) as exc_info:
            converter.convert(docx)
        assert exc_info.value.returncode == 1
        assert "error message" in (exc_info.value.stderr or "")


@pytest.mark.slow
def test_libreoffice_converter_returns_bytes():
    """Integration test: real LibreOffice conversion produces PDF bytes."""
    import shutil

    if not shutil.which("soffice"):
        pytest.skip("LibreOffice (soffice) not installed")

    docx = make_docx(["Hello from wordforge"])
    converter = LibreOfficeConverter(timeout=120)
    pdf = converter.convert(docx)
    assert pdf[:4] == b"%PDF"


@pytest.mark.slow
def test_pdf_output_starts_with_pdf_magic_bytes_real():
    """Real LibreOffice output starts with %PDF."""
    import shutil

    if not shutil.which("soffice"):
        pytest.skip("LibreOffice (soffice) not installed")

    docx = make_docx(["PDF test"])
    pdf = wordforge.to_pdf(docx)
    assert pdf[:4] == b"%PDF"
