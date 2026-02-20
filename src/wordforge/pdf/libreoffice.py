"""LibreOffice-based PDF converter."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from ..exceptions import PdfError
from .base import PdfConverter


class LibreOfficeConverter(PdfConverter):
    """Convert .docx to PDF using LibreOffice's headless mode.

    Requires ``soffice`` (or the path passed as *executable*) to be installed
    and accessible on PATH.
    """

    def __init__(
        self,
        executable: str = "soffice",
        timeout: int = 60,
    ) -> None:
        self._executable = executable
        self._timeout = timeout

    def convert(self, docx_bytes: bytes) -> bytes:
        """Convert *docx_bytes* to PDF via LibreOffice subprocess.

        Raises:
            PdfError: if LibreOffice is not found, times out, or exits non-zero.
        """
        exe = shutil.which(self._executable) or self._executable

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            docx_file = tmp_path / "input.docx"
            docx_file.write_bytes(docx_bytes)

            cmd = [
                exe,
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(tmp_path),
                str(docx_file),
            ]

            try:
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    timeout=self._timeout,
                    check=True,
                )
            except FileNotFoundError:
                raise PdfError(
                    f"LibreOffice executable not found: {self._executable!r}. "
                    "Install LibreOffice and ensure it is on PATH.",
                    returncode=None,
                    stderr=None,
                )
            except subprocess.TimeoutExpired:
                raise PdfError(
                    f"LibreOffice conversion timed out after {self._timeout}s",
                    returncode=None,
                    stderr=None,
                )
            except subprocess.CalledProcessError as exc:
                raise PdfError(
                    f"LibreOffice exited with code {exc.returncode}",
                    returncode=exc.returncode,
                    stderr=exc.stderr.decode(errors="replace") if exc.stderr else None,
                ) from exc

            pdf_file = tmp_path / "input.pdf"
            if not pdf_file.exists():
                raise PdfError(
                    "LibreOffice did not produce a PDF output file",
                    returncode=0,
                    stderr=None,
                )
            return pdf_file.read_bytes()
