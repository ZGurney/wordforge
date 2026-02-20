"""Abstract base class for PDF converters."""

from abc import ABC, abstractmethod


class PdfConverter(ABC):
    """Convert a .docx bytes blob to PDF bytes."""

    @abstractmethod
    def convert(self, docx_bytes: bytes) -> bytes:
        """Convert *docx_bytes* to PDF and return PDF bytes."""
        ...
