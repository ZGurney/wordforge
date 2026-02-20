"""Wordforge exception hierarchy."""


class WordforgeError(Exception):
    """Base exception for all wordforge errors."""


class RenderError(WordforgeError):
    """Jinja2 syntax or runtime error during rendering."""

    def __init__(
        self,
        message: str,
        *,
        paragraph_index: int | None = None,
        token: str | None = None,
    ) -> None:
        super().__init__(message)
        self.paragraph_index = paragraph_index
        self.token = token


class MissingVariableError(WordforgeError):
    """Raised in strict mode when an undefined variable is referenced."""

    def __init__(self, message: str, *, variables: list[str] | None = None) -> None:
        super().__init__(message)
        self.variables: list[str] = variables or []


class BlockError(WordforgeError):
    """Unclosed blocks, bad nesting, or unsupported block structures."""

    def __init__(
        self,
        message: str,
        *,
        marker: str = "",
        paragraph_index: int | None = None,
    ) -> None:
        super().__init__(message)
        self.marker = marker
        self.paragraph_index = paragraph_index


class PdfError(WordforgeError):
    """LibreOffice conversion failure."""

    def __init__(
        self,
        message: str,
        *,
        returncode: int | None = None,
        stderr: str | None = None,
    ) -> None:
        super().__init__(message)
        self.returncode = returncode
        self.stderr = stderr
