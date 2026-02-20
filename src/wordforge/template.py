"""Template: variable discovery and schema introspection."""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

from lxml import etree

from .xml.normalise import normalise
from .xml.ns import W_T

if TYPE_CHECKING:
    from .document import Document

# Matches {{ expr }} tokens; captures the inner expression
_EXPR_RE = re.compile(r"\{\{(.*?)\}\}", re.DOTALL)
# Matches {% block %} tokens
_BLOCK_RE = re.compile(r"\{%-?\s*(if|elif|else|endif|for|endfor)(\s+.*)?\s*-?%\}", re.DOTALL)
# Simple identifier regex
_IDENT_RE = re.compile(r"\b([a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)*)\b")

# Jinja2 built-ins / keywords to exclude from variable lists
_JINJA2_BUILTINS = frozenset(
    [
        "true", "false", "none", "True", "False", "None",
        "loop", "range", "lipsum", "dict", "class", "title",
        "in", "is", "not", "and", "or", "if", "else",
        "import", "from", "set", "block", "extends",
        "for", "endfor", "endif", "elif",
        "length", "upper", "lower", "sort",
        "wordify", "date_format", "currency", "nl2br",
        "int", "float", "str", "list", "tuple",
    ]
)


class Template:
    """A loaded .docx template with variable introspection."""

    def __init__(self, data: bytes) -> None:
        self._data = data

    @classmethod
    def from_file(cls, path: str | Path) -> Template:
        return cls(Path(path).read_bytes())

    @classmethod
    def from_bytes(cls, data: bytes) -> Template:
        return cls(data)

    def variables(self) -> list[str]:
        """All {{ var }} references found anywhere in the template."""
        vars_: set[str] = set()
        full_text = " ".join(self._all_texts())

        # Inline expressions: {{ expr }}
        for m in _EXPR_RE.finditer(full_text):
            vars_.update(_extract_identifiers(m.group(1)))

        # For-loop iterables: {% for var in expr %} — extract from the iterable
        _FOR_RE = re.compile(r"\{%-?\s*for\s+\w+\s+in\s+([^%]+?)\s*-?%\}", re.DOTALL)
        for m in _FOR_RE.finditer(full_text):
            vars_.update(_extract_identifiers(m.group(1)))

        # If/elif conditions: {% if expr %} / {% elif expr %}
        _IF_RE = re.compile(r"\{%-?\s*(?:if|elif)\s+([^%]+?)\s*-?%\}", re.DOTALL)
        for m in _IF_RE.finditer(full_text):
            vars_.update(_extract_identifiers(m.group(1)))

        return sorted(vars_)

    def required_variables(self) -> list[str]:
        """Variables referenced outside any {% if %} block (always needed)."""
        all_vars = set(self.variables())
        conditional_vars = self._conditional_variables()
        required = all_vars - conditional_vars
        return sorted(required)

    def render(self, context: dict, *, strict: bool = False) -> Document:
        """Render this template and return a Document."""
        from .document import Document
        from .jinja_env import make_env
        from .renderer import Renderer

        env = make_env(strict=strict)
        rendered = Renderer(env).render(self._data, context)
        return Document(rendered)

    # ── Private helpers ───────────────────────────────────────────────────────

    def _all_texts(self) -> list[str]:
        """Collect all text from all processable XML parts."""
        texts: list[str] = []
        with zipfile.ZipFile(io.BytesIO(self._data)) as zf:
            for name in zf.namelist():
                if _is_processable(name):
                    xml_bytes = zf.read(name)
                    root = etree.fromstring(xml_bytes)
                    normalise(root)
                    for t in root.iter(W_T):
                        if t.text:
                            texts.append(t.text)
        return texts

    def _conditional_variables(self) -> set[str]:
        """Return variables that only appear inside {% if %} blocks."""
        inside_vars: set[str] = set()
        with zipfile.ZipFile(io.BytesIO(self._data)) as zf:
            for name in zf.namelist():
                if _is_processable(name):
                    xml_bytes = zf.read(name)
                    root = etree.fromstring(xml_bytes)
                    normalise(root)
                    texts = [t.text or "" for t in root.iter(W_T)]
                    full = " ".join(texts)
                    inside_vars.update(_vars_inside_if(full))
        return inside_vars


def _is_processable(name: str) -> bool:
    if name == "word/document.xml":
        return True
    if name.startswith("word/") and name.endswith(".xml"):
        base = name[len("word/"):]
        if base.startswith("header") or base.startswith("footer"):
            return True
    return False


def _extract_identifiers(expr: str) -> set[str]:
    """Extract variable names from a Jinja2 expression string."""
    found: set[str] = set()
    for m in _IDENT_RE.finditer(expr):
        name = m.group(1).split(".")[0]  # Take the root identifier
        if name not in _JINJA2_BUILTINS:
            found.add(name)
    return found


def _vars_inside_if(full_text: str) -> set[str]:
    """Find variable names that appear exclusively inside {% if %} blocks."""
    inside: set[str] = set()
    depth = 0

    # Use [^%]* to avoid greedily consuming embedded %} delimiters.
    # This correctly tokenises each tag independently.
    combined = re.compile(
        r"(\{\{(.*?)\}\}|\{%-?\s*(if|elif|else|endif|for|endfor)\b([^%]*)-?%\})",
        re.DOTALL,
    )
    for m in combined.finditer(full_text):
        token = m.group(0)
        if token.startswith("{{"):
            if depth > 0:
                inside.update(_extract_identifiers(m.group(2) or ""))
        elif token.startswith("{%"):
            tag = (m.group(3) or "").strip().lower()
            if tag == "if":
                depth += 1
            elif tag == "endif":
                depth = max(0, depth - 1)

    return inside
