"""Pass 1: Multi-paragraph {% if %} / {% for %} block processing."""

from __future__ import annotations

import copy
import re
from typing import TYPE_CHECKING

from lxml import etree

from ..exceptions import BlockError, RenderError
from .ns import W_P, W_T, W_TBL

if TYPE_CHECKING:
    from jinja2 import Environment

_VALID_TAGS = frozenset(("if", "elif", "else", "endif", "for", "endfor"))


def _para_text(para: etree._Element) -> str:
    """Return the concatenated text content of a paragraph."""
    return "".join(t.text or "" for t in para.iter(W_T))


def _get_marker(elem: etree._Element) -> tuple[str, str] | None:
    """Return (tag, expr) if *elem* is a block marker paragraph, else None.

    A paragraph is a marker only when its entire text content is *exactly one*
    Jinja2 block tag — nothing before or after it.  We enforce this by
    requiring there is no embedded ``%}`` in the inner content.
    """
    if elem.tag != W_P:
        return None
    text = _para_text(elem).strip()

    # Must begin and end with block delimiters
    if not (text.startswith("{%") and text.endswith("%}")):
        return None

    # Extract content between {% and %} and strip optional trimming dashes
    inner = text[2:-2].lstrip("-").rstrip("-").strip()

    # An embedded %} means this paragraph contains multiple tags (not a marker)
    if "%}" in inner:
        return None

    parts = inner.split(None, 1)
    if not parts:
        return None
    tag = parts[0].lower()
    if tag not in _VALID_TAGS:
        return None

    expr = parts[1].strip() if len(parts) > 1 else ""
    return (tag, expr)


def eval_condition(env: Environment, expr: str, context: dict) -> bool:
    """Evaluate a Jinja2 boolean expression."""
    try:
        src = f"{{% if ({expr}) %}}__wf_true__{{% else %}}__wf_false__{{% endif %}}"
        tmpl = env.from_string(src)
        return tmpl.render(**context) == "__wf_true__"
    except Exception as exc:
        raise RenderError(f"Error evaluating condition: {expr!r}") from exc


def eval_iterable(env: Environment, expr: str, context: dict) -> list:
    """Evaluate a Jinja2 iterable expression and return a list."""
    captured: dict = {}

    def _capture(val):
        captured["val"] = val
        return ""

    try:
        capture_ctx = dict(context)
        capture_ctx["__wf_capture__"] = _capture
        tmpl = env.from_string(f"{{{{ __wf_capture__({expr}) }}}}")
        tmpl.render(**capture_ctx)
    except Exception as exc:
        raise RenderError(f"Error evaluating for expression: {expr!r}") from exc

    val = captured.get("val")
    if val is None:
        return []
    from jinja2 import Undefined
    if isinstance(val, Undefined):
        return []
    return list(val)


def _parse_for_expr(expr: str) -> tuple[str, str]:
    """Parse 'var in iterable_expr' into (var_name, iterable_expr)."""
    # Support 'var in expr' — var is always a single identifier
    m = re.match(r"^(\w+)\s+in\s+(.+)$", expr, re.DOTALL)
    if m is None:
        raise BlockError(
            f"Invalid for expression: {expr!r}",
            marker="for",
        )
    return m.group(1), m.group(2).strip()


def process_elements(
    elements: list[etree._Element],
    context: dict,
    env: Environment,
) -> list[etree._Element]:
    """Apply Pass 1 (block processing) and Pass 2 (inline rendering) to *elements*.

    Returns a new list of processed elements (block markers are removed,
    loop bodies are expanded, inline Jinja2 expressions are rendered).
    """
    from .span import render_paragraph

    result: list[etree._Element] = []
    i = 0
    while i < len(elements):
        elem = elements[i]
        marker = _get_marker(elem)

        if marker is None:
            # Regular element: apply table processing recursively, then inline render
            if elem.tag == W_TBL:
                from .tables import process_table
                process_table(elem, context, env)
            else:
                # Paragraph or other element: apply inline rendering
                if elem.tag == W_P:
                    render_paragraph(elem, env, context)
            result.append(elem)
            i += 1
            continue

        tag, expr = marker

        if tag == "if":
            branches, end_idx = _collect_if_branches(elements, i)
            kept = _evaluate_if_branches(branches, context, env)
            # Recursive: apply full pipeline to the kept branch elements
            processed = process_elements(kept, context, env)
            result.extend(processed)
            i = end_idx + 1

        elif tag == "for":
            body, end_idx = _collect_for_body(elements, i)
            var_name, iter_expr = _parse_for_expr(expr)
            iterable = eval_iterable(env, iter_expr, context)
            for item in iterable:
                child_ctx = {**context, var_name: item}
                body_copies = [copy.deepcopy(e) for e in body]
                processed = process_elements(body_copies, child_ctx, env)
                result.extend(processed)
            i = end_idx + 1

        else:
            # Stray elif/else/endif/endfor at top level — skip
            i += 1

    return result


def _collect_if_branches(
    elements: list[etree._Element],
    start_idx: int,
) -> tuple[list[tuple[str | None, list[etree._Element]]], int]:
    """Collect all branches of an if/elif/else/endif construct.

    Returns:
        (branches, end_idx)
        branches: list of (condition_expr_or_None, body_elements)
        end_idx: index of the {% endif %} element
    """
    _, if_expr = _get_marker(elements[start_idx])  # type: ignore[misc]

    branches: list[tuple[str | None, list[etree._Element]]] = []
    current_cond: str | None = if_expr
    current_body: list[etree._Element] = []
    depth = 0
    i = start_idx + 1

    while i < len(elements):
        elem = elements[i]
        marker = _get_marker(elem)

        if marker is None:
            current_body.append(elem)
            i += 1
            continue

        tag, tag_expr = marker

        if tag in ("if", "for"):
            depth += 1
            current_body.append(elem)
            i += 1
        elif tag in ("endif", "endfor") and depth > 0:
            depth -= 1
            current_body.append(elem)
            i += 1
        elif tag == "elif" and depth == 0:
            branches.append((current_cond, current_body))
            current_cond = tag_expr
            current_body = []
            i += 1
        elif tag == "else" and depth == 0:
            branches.append((current_cond, current_body))
            current_cond = None  # else branch
            current_body = []
            i += 1
        elif tag == "endif" and depth == 0:
            branches.append((current_cond, current_body))
            return branches, i
        else:
            current_body.append(elem)
            i += 1

    raise BlockError(
        "Unclosed {% if %} block — no matching {% endif %} found",
        marker="if",
        paragraph_index=start_idx,
    )


def _evaluate_if_branches(
    branches: list[tuple[str | None, list[etree._Element]]],
    context: dict,
    env: Environment,
) -> list[etree._Element]:
    """Evaluate branch conditions and return the body of the first matching branch."""
    for cond, body in branches:
        if cond is None:
            # else branch — always matches
            return list(body)
        if eval_condition(env, cond, context):
            return list(body)
    return []  # No branch matched (e.g., {% if False %}{% endif %})


def _collect_for_body(
    elements: list[etree._Element],
    start_idx: int,
) -> tuple[list[etree._Element], int]:
    """Collect the body of a {% for %} block.

    Returns:
        (body_elements, end_idx)
        end_idx: index of the {% endfor %} element
    """
    depth = 0
    body: list[etree._Element] = []
    i = start_idx + 1

    while i < len(elements):
        elem = elements[i]
        marker = _get_marker(elem)

        if marker is None:
            body.append(elem)
            i += 1
            continue

        tag, _ = marker

        if tag in ("if", "for"):
            depth += 1
            body.append(elem)
            i += 1
        elif tag in ("endif", "endfor") and depth > 0:
            depth -= 1
            body.append(elem)
            i += 1
        elif tag == "endfor" and depth == 0:
            return body, i
        else:
            body.append(elem)
            i += 1

    raise BlockError(
        "Unclosed {% for %} block — no matching {% endfor %} found",
        marker="for",
        paragraph_index=start_idx,
    )
