"""Pass 1 (table): table-row {% for %} loop expansion."""

from __future__ import annotations

import copy
import re
from typing import TYPE_CHECKING

from lxml import etree

from ..exceptions import BlockError
from .ns import W_P, W_T, W_TC, W_TR, W_TR_PR

if TYPE_CHECKING:
    from jinja2 import Environment


def _first_cell_first_para(row: etree._Element) -> etree._Element | None:
    """Return the first <w:p> in the first <w:tc> of a row, or None."""
    first_tc = row.find(W_TC)
    if first_tc is None:
        return None
    return first_tc.find(W_P)


def _row_marker(row: etree._Element) -> tuple[str, str] | None:
    """Check if the first cell's first paragraph is a block marker."""
    from .blocks import _get_marker

    para = _first_cell_first_para(row)
    if para is None:
        return None
    return _get_marker(para)


def process_table(table: etree._Element, context: dict, env: "Environment") -> None:
    """Process a table's rows in-place.

    Handles {% for %} row-level loops (when the marker is in the first
    paragraph of the first cell of a row).  All other rows are processed
    at the cell/paragraph level.
    """
    from .blocks import _collect_for_body, _parse_for_expr, eval_iterable, process_elements

    rows = list(table.findall(W_TR))
    new_rows: list[etree._Element] = []
    i = 0

    while i < len(rows):
        row = rows[i]
        marker = _row_marker(row)

        if marker is not None and marker[0] == "for":
            var_name, iter_expr = _parse_for_expr(marker[1])
            iterable = eval_iterable(env, iter_expr, context)

            # Collect body rows until matching {% endfor %}
            body_rows, end_idx = _collect_for_body_rows(rows, i)

            for item in iterable:
                child_ctx = {**context, var_name: item}
                for template_row in body_rows:
                    cloned = copy.deepcopy(template_row)
                    # Process each cell in the cloned row
                    for tc in cloned.findall(W_TC):
                        cell_children = list(tc)
                        processed = process_elements(cell_children, child_ctx, env)
                        for child in list(tc):
                            tc.remove(child)
                        for child in processed:
                            tc.append(child)
                    new_rows.append(cloned)

            i = end_idx + 1

        else:
            # Regular row: recurse into cells
            for tc in row.findall(W_TC):
                cell_children = list(tc)
                processed = process_elements(cell_children, context, env)
                for child in list(tc):
                    tc.remove(child)
                for child in processed:
                    tc.append(child)
            new_rows.append(row)
            i += 1

    # Replace table's rows with new_rows
    for row in list(table.findall(W_TR)):
        table.remove(row)

    # Find position after any <w:tblPr>/<w:tblGrid> to insert rows
    insert_idx = 0
    for idx, child in enumerate(table):
        if child.tag not in (
            "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tblPr",
            "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tblGrid",
        ):
            break
        insert_idx = idx + 1

    for j, row in enumerate(new_rows):
        table.insert(insert_idx + j, row)


def _collect_for_body_rows(
    rows: list[etree._Element],
    start_idx: int,
) -> tuple[list[etree._Element], int]:
    """Collect the row loop body between {% for %} and {% endfor %} rows.

    Returns (body_rows, end_idx) where end_idx is the index of the
    {% endfor %} row.
    """
    depth = 0
    body: list[etree._Element] = []
    i = start_idx + 1

    while i < len(rows):
        row = rows[i]
        marker = _row_marker(row)

        if marker is None:
            body.append(row)
            i += 1
            continue

        tag, _ = marker

        if tag in ("if", "for"):
            depth += 1
            body.append(row)
            i += 1
        elif tag in ("endif", "endfor") and depth > 0:
            depth -= 1
            body.append(row)
            i += 1
        elif tag == "endfor" and depth == 0:
            return body, i
        else:
            body.append(row)
            i += 1

    raise BlockError(
        "Unclosed table {% for %} — no matching {% endfor %} row found",
        marker="for",
        paragraph_index=start_idx,
    )
