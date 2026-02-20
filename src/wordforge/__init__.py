"""wordforge — Pure-Python Word document Jinja2 templating library.

Public API
----------
render(template, context, *, strict=False) -> bytes
    One-shot render: accepts a path, bytes, or file-like, returns .docx bytes.

to_pdf(docx, *, backend=None) -> bytes
    Convert .docx bytes to PDF (requires LibreOffice by default).

Template
    Class for introspecting variables and rendering a template.

Document
    Class wrapping rendered .docx bytes with save/export helpers.
"""

from pathlib import Path
from typing import Union

from .document import Document
from .exceptions import BlockError, MissingVariableError, PdfError, RenderError, WordforgeError
from .pdf.base import PdfConverter
from .template import Template

__all__ = [
    "render",
    "to_pdf",
    "Template",
    "Document",
    "PdfConverter",
    "WordforgeError",
    "RenderError",
    "MissingVariableError",
    "BlockError",
    "PdfError",
]

__version__ = "0.1.0"


def render(
    template: Union[str, Path, bytes],
    context: dict,
    *,
    strict: bool = False,
) -> bytes:
    """Render a .docx Jinja2 template and return the rendered bytes.

    Args:
        template: Path to a .docx file, or raw .docx bytes.
        context:  Dictionary of template variables.
        strict:   If True, raise MissingVariableError for undefined variables.

    Returns:
        Rendered .docx as bytes.
    """
    if isinstance(template, (str, Path)):
        data = Path(template).read_bytes()
    else:
        data = template

    from .jinja_env import make_env
    from .renderer import Renderer

    env = make_env(strict=strict)
    return Renderer(env).render(data, context)


def to_pdf(
    docx: bytes,
    *,
    backend: "PdfConverter | None" = None,
) -> bytes:
    """Convert rendered .docx bytes to PDF.

    Args:
        docx:    .docx bytes to convert.
        backend: PdfConverter implementation (default: LibreOfficeConverter).

    Returns:
        PDF bytes.
    """
    if backend is None:
        from .pdf.libreoffice import LibreOfficeConverter

        backend = LibreOfficeConverter()
    return backend.convert(docx)
