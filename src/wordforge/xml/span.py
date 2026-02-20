"""Pass 2: TextSpan extraction, Jinja2 inline rendering, and run reconstruction."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from lxml import etree

import jinja2

from ..exceptions import WordforgeError
from .ns import (
    W_BR,
    W_DRAWING,
    W_FLD_CHAR,
    W_FLD_SIMPLE,
    W_HYPERLINK,
    W_INSTR_TEXT,
    W_NO_BREAK_HYPHEN,
    W_P,
    W_PPR,
    W_R,
    W_RPR,
    W_T,
    W_TAB,
    XML_SPACE,
    W,
    qn,
)

if TYPE_CHECKING:
    from jinja2 import Environment

# Jinja2 token regex: matches {{ }}, {% %}, {# #}
_TOKEN_RE = re.compile(r"(\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\})", re.DOTALL)

W_BOOKMARK_START = qn("bookmarkStart")
W_BOOKMARK_END = qn("bookmarkEnd")


@dataclass
class TextSpan:
    """A piece of text from one or more runs sharing the same formatting."""

    text: str
    fmt: bytes | None  # serialised <w:rPr>; None = no formatting

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, TextSpan):
            return NotImplemented
        return self.text == other.text and self.fmt == other.fmt


@dataclass
class Anchor:
    """An opaque non-text element preserved verbatim in the paragraph."""

    element: etree._Element


@dataclass
class HyperlinkSpan:
    """Spans extracted from inside a <w:hyperlink>."""

    spans: list[TextSpan | Anchor]
    rel_id: str | None
    element: etree._Element  # Original hyperlink element (for attribute copying)


ParagraphElement = TextSpan | Anchor | HyperlinkSpan


def extract_spans(para: etree._Element) -> list[ParagraphElement]:
    """Extract a flat list of ParagraphElements from a paragraph's children."""
    elements: list[ParagraphElement] = []

    for child in para:
        if child.tag == W_PPR:
            continue  # Paragraph properties: skip
        elif child.tag == W_R:
            elements.extend(_extract_run_spans(child))
        elif child.tag == W_HYPERLINK:
            elements.append(_extract_hyperlink(child))
        else:
            # Bookmark, field, drawing, etc.: preserve as Anchor
            elements.append(Anchor(child))

    # Merge adjacent TextSpans with identical formatting
    return _merge_spans(elements)


def render_paragraph(para: etree._Element, env: "Environment", context: dict) -> None:
    """Render Jinja2 expressions in a paragraph (in-place).

    Hot path: if the paragraph contains no '{', skip all processing.
    """
    # Cheap text check
    full_text = "".join(t.text or "" for t in para.iter(W_T))
    if "{" not in full_text:
        return

    elements = extract_spans(para)
    rendered = _render_elements(elements, env, context)
    _reconstruct_runs(para, rendered)


def _extract_run_spans(run: etree._Element) -> list[TextSpan | Anchor]:
    """Extract spans from a single <w:r> element."""
    rpr = run.find(W_RPR)
    fmt = etree.tostring(rpr) if rpr is not None else None

    spans: list[TextSpan | Anchor] = []
    current_text = ""

    for child in run:
        if child.tag == W_RPR:
            continue
        elif child.tag == W_T:
            current_text += child.text or ""
        elif child.tag in (W_BR, W_TAB, W_NO_BREAK_HYPHEN):
            if current_text:
                spans.append(TextSpan(current_text, fmt))
                current_text = ""
            spans.append(Anchor(copy.deepcopy(child)))
        # Other run-level elements are ignored (e.g., w:sym)

    if current_text:
        spans.append(TextSpan(current_text, fmt))

    return spans


def _extract_hyperlink(hyperlink: etree._Element) -> HyperlinkSpan:
    """Extract spans from a <w:hyperlink> element."""
    R_ID = qn("id", "http://schemas.openxmlformats.org/officeDocument/2006/relationships")
    rel_id = hyperlink.get(R_ID)

    inner: list[TextSpan | Anchor] = []
    for child in hyperlink:
        if child.tag == W_R:
            inner.extend(_extract_run_spans(child))
        else:
            inner.append(Anchor(child))

    return HyperlinkSpan(spans=_merge_spans(inner), rel_id=rel_id, element=hyperlink)


def _merge_spans(elements: list[ParagraphElement]) -> list[ParagraphElement]:
    """Merge adjacent TextSpans that share identical formatting."""
    result: list[ParagraphElement] = []
    for elem in elements:
        if (
            isinstance(elem, TextSpan)
            and result
            and isinstance(result[-1], TextSpan)
            and result[-1].fmt == elem.fmt
        ):
            result[-1] = TextSpan(result[-1].text + elem.text, elem.fmt)
        else:
            result.append(elem)
    return result


# ── Rendering ────────────────────────────────────────────────────────────────

def _render_elements(
    elements: list[ParagraphElement],
    env: "Environment",
    context: dict,
) -> list[ParagraphElement]:
    """Render Jinja2 expressions across a list of ParagraphElements."""
    result: list[ParagraphElement] = []
    group: list[TextSpan] = []

    def flush_group() -> None:
        if group:
            result.extend(_render_span_group(group, env, context))
            group.clear()

    for elem in elements:
        if isinstance(elem, TextSpan):
            group.append(elem)
        elif isinstance(elem, HyperlinkSpan):
            flush_group()
            rendered_inner = _render_elements(elem.spans, env, context)
            result.append(HyperlinkSpan(rendered_inner, elem.rel_id, elem.element))
        else:  # Anchor
            flush_group()
            result.append(elem)

    flush_group()
    return result


def _render_span_group(
    spans: list[TextSpan],
    env: "Environment",
    context: dict,
) -> list[TextSpan]:
    """Render Jinja2 tokens within a consecutive group of TextSpans.

    Returns a new list of TextSpans with all {{ expr }} tokens replaced.
    Formatting is re-attributed: rendered values inherit the formatting of
    the TextSpan that contained the opening '{{'.
    """
    # Build merged text and track character-range → fmt mapping
    merged = ""
    ranges: list[tuple[int, int, bytes | None]] = []  # (start, end, fmt)
    for span in spans:
        start = len(merged)
        merged += span.text
        ranges.append((start, len(merged), span.fmt))

    if "{" not in merged:
        return list(spans)

    # If the merged text contains block tags {% %}, render the whole thing as a
    # single Jinja2 template.  Block tags affect flow control across the whole
    # string so they cannot be processed token-by-token.
    if "{%" in merged:
        try:
            rendered = env.from_string(merged).render(**context)
        except (WordforgeError, jinja2.UndefinedError):
            raise
        except Exception:
            rendered = merged
        return [TextSpan(rendered, spans[0].fmt if spans else None)]

    # Tokenise: split into (type, content, position_in_merged)
    segments: list[tuple[str, str, int]] = []
    last_end = 0
    for m in _TOKEN_RE.finditer(merged):
        if m.start() > last_end:
            segments.append(("literal", merged[last_end : m.start()], last_end))
        segments.append(("token", m.group(), m.start()))
        last_end = m.end()
    if last_end < len(merged):
        segments.append(("literal", merged[last_end:], last_end))

    if not any(t == "token" for t, _, _ in segments):
        # No tokens found at all; render the whole thing
        try:
            rendered = env.from_string(merged).render(**context)
        except (WordforgeError, jinja2.UndefinedError):
            raise
        except Exception:
            rendered = merged
        return [TextSpan(rendered, spans[0].fmt if spans else None)]

    # Render each {{ expr }} segment separately, preserving per-span formatting
    result: list[TextSpan] = []
    for seg_type, content, pos in segments:
        fmt = _fmt_at(pos, ranges)
        if seg_type == "literal":
            if content:
                result.append(TextSpan(content, fmt))
        else:
            try:
                rendered_val = env.from_string(content).render(**context)
            except (WordforgeError, jinja2.UndefinedError):
                raise
            except Exception:
                rendered_val = content
            # Always emit a span, even if empty (preserves surrounding spacing)
            result.append(TextSpan(rendered_val, fmt))

    # Merge adjacent spans with same fmt
    return _merge_text_spans(result)


def _fmt_at(pos: int, ranges: list[tuple[int, int, bytes | None]]) -> bytes | None:
    """Return the formatting bytes for the character at *pos* in the merged string."""
    for start, end, fmt in ranges:
        if start <= pos < end:
            return fmt
    # Position is at or past the end — use last span's fmt
    return ranges[-1][2] if ranges else None


def _merge_text_spans(spans: list[TextSpan]) -> list[TextSpan]:
    result: list[TextSpan] = []
    for span in spans:
        if result and result[-1].fmt == span.fmt:
            result[-1] = TextSpan(result[-1].text + span.text, span.fmt)
        else:
            result.append(span)
    return result


# ── Run reconstruction ───────────────────────────────────────────────────────

def _reconstruct_runs(para: etree._Element, elements: list[ParagraphElement]) -> None:
    """Replace paragraph's run children with the rendered ParagraphElement list."""
    # Collect children to keep (pPr + Anchors that are paragraph-level elements)
    ppr = para.find(W_PPR)

    # Remove all direct children except pPr
    for child in list(para):
        if child.tag != qn("pPr"):
            para.remove(child)

    # Re-add pPr first
    if ppr is not None and len(para) == 0:
        para.insert(0, ppr)

    # Append rendered elements
    for elem in elements:
        if isinstance(elem, TextSpan):
            run = _make_run(elem)
            para.append(run)
        elif isinstance(elem, HyperlinkSpan):
            new_hl = _rebuild_hyperlink(elem)
            para.append(new_hl)
        else:  # Anchor
            para.append(elem.element)

    # Final pass: merge adjacent <w:r> elements with identical <w:rPr>
    _merge_adjacent_runs(para)


def _make_run(span: TextSpan) -> etree._Element:
    """Create a <w:r> element from a TextSpan."""
    run = etree.SubElement(etree.Element("dummy"), W_R)
    run = etree.Element(W_R)
    if span.fmt is not None:
        rpr = etree.fromstring(span.fmt)
        run.append(rpr)
    t = etree.SubElement(run, W_T)
    t.text = span.text
    if span.text and span.text != span.text.strip():
        t.set(XML_SPACE, "preserve")
    return run


def _rebuild_hyperlink(span: HyperlinkSpan) -> etree._Element:
    """Create a new <w:hyperlink> element with rendered inner spans."""
    # Clone original element without children
    new_hl = etree.Element(span.element.tag, attrib=dict(span.element.attrib),
                           nsmap=span.element.nsmap)
    for inner in span.spans:
        if isinstance(inner, TextSpan):
            new_hl.append(_make_run(inner))
        elif isinstance(inner, HyperlinkSpan):
            new_hl.append(_rebuild_hyperlink(inner))
        else:
            new_hl.append(inner.element)
    return new_hl


def _merge_adjacent_runs(para: etree._Element) -> None:
    """Merge consecutive <w:r> elements that share identical <w:rPr>."""
    children = list(para)
    i = 0
    while i < len(children) - 1:
        curr = children[i]
        nxt = children[i + 1]
        if curr.tag == W_R and nxt.tag == W_R:
            curr_rpr = etree.tostring(curr.find(W_RPR)) if curr.find(W_RPR) is not None else None
            nxt_rpr = etree.tostring(nxt.find(W_RPR)) if nxt.find(W_RPR) is not None else None
            if curr_rpr == nxt_rpr:
                # Append nxt's text to curr
                curr_t = curr.find(W_T)
                nxt_t = nxt.find(W_T)
                curr_text = curr_t.text or "" if curr_t is not None else ""
                nxt_text = nxt_t.text or "" if nxt_t is not None else ""
                merged_text = curr_text + nxt_text
                if curr_t is None:
                    curr_t = etree.SubElement(curr, W_T)
                curr_t.text = merged_text
                if merged_text != merged_text.strip():
                    curr_t.set(XML_SPACE, "preserve")
                para.remove(nxt)
                children = list(para)
                continue
        i += 1
