"""Document: wraps rendered .docx bytes with save/export helpers."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .pdf.base import PdfConverter


class Document:
    """A rendered Word document held in memory as bytes."""

    def __init__(self, data: bytes) -> None:
        self._data = data

    def save(self, path: str | Path) -> None:
        """Write the document to *path*."""
        Path(path).write_bytes(self._data)

    def to_bytes(self) -> bytes:
        """Return the raw .docx bytes."""
        return self._data

    def to_pdf(self, *, backend: "PdfConverter | None" = None) -> bytes:
        """Convert to PDF using *backend* (defaults to LibreOfficeConverter)."""
        if backend is None:
            from .pdf.libreoffice import LibreOfficeConverter

            backend = LibreOfficeConverter()
        return backend.convert(self._data)
