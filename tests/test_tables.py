"""Tests for Pass 1 (tables): table-row {% for %} loop expansion."""

import pytest
from lxml import etree

from wordforge.exceptions import BlockError
from wordforge.jinja_env import make_env
from wordforge.xml.ns import W, W_P, W_R, W_T, W_TC, W_TR, qn
from wordforge.xml.tables import process_table

ENV = make_env()


# ── Helpers ───────────────────────────────────────────────────────────────────

def _para(text: str) -> etree._Element:
    para = etree.Element(W_P, nsmap={"w": W})
    r = etree.SubElement(para, W_R)
    t = etree.SubElement(r, W_T)
    t.text = text
    return para


def _cell(*texts: str) -> etree._Element:
    tc = etree.Element(W_TC, nsmap={"w": W})
    for text in texts:
        tc.append(_para(text))
    return tc


def _row(*cells: etree._Element) -> etree._Element:
    tr = etree.Element(W_TR, nsmap={"w": W})
    for cell in cells:
        tr.append(cell)
    return tr


def _table(*rows: etree._Element) -> etree._Element:
    tbl = etree.Element(qn("tbl"), nsmap={"w": W})
    for row in rows:
        tbl.append(row)
    return tbl


def _cell_text(tc: etree._Element) -> str:
    return "".join(t.text or "" for t in tc.iter(W_T))


def _table_texts(tbl: etree._Element) -> list[list[str]]:
    result = []
    for tr in tbl.findall(W_TR):
        result.append([_cell_text(tc) for tc in tr.findall(W_TC)])
    return result


# ── Tests ─────────────────────────────────────────────────────────────────────

def test_table_for_loop_empty_list():
    """Empty iterable removes all body rows."""
    tbl = _table(
        _row(_cell("{% for row in rows %}")),
        _row(_cell("{{ row.name }}"), _cell("{{ row.value }}")),
        _row(_cell("{% endfor %}")),
    )
    process_table(tbl, {"rows": []}, ENV)
    rows = tbl.findall(W_TR)
    assert rows == []


def test_table_for_loop_single_row():
    """Single item expands to one body row."""
    tbl = _table(
        _row(_cell("{% for item in items %}")),
        _row(_cell("{{ item }}")),
        _row(_cell("{% endfor %}")),
    )
    process_table(tbl, {"items": ["hello"]}, ENV)
    texts = _table_texts(tbl)
    assert texts == [["hello"]]


def test_table_for_loop_multiple_rows():
    """Three items produce three body rows."""
    tbl = _table(
        _row(_cell("{% for item in items %}")),
        _row(_cell("{{ item }}")),
        _row(_cell("{% endfor %}")),
    )
    process_table(tbl, {"items": ["a", "b", "c"]}, ENV)
    texts = _table_texts(tbl)
    assert texts == [["a"], ["b"], ["c"]]


def test_table_for_loop_variable_substitution_in_cells():
    """Variables in multiple cells are substituted correctly."""
    tbl = _table(
        _row(_cell("{% for row in rows %}")),
        _row(_cell("{{ row.name }}"), _cell("{{ row.value }}")),
        _row(_cell("{% endfor %}")),
    )
    rows = [{"name": "Alice", "value": "100"}, {"name": "Bob", "value": "200"}]
    process_table(tbl, {"rows": rows}, ENV)
    texts = _table_texts(tbl)
    assert texts == [["Alice", "100"], ["Bob", "200"]]


def test_table_for_loop_markers_removed():
    """{% for %} and {% endfor %} rows are not in the output."""
    tbl = _table(
        _row(_cell("{% for item in items %}")),
        _row(_cell("{{ item }}")),
        _row(_cell("{% endfor %}")),
    )
    process_table(tbl, {"items": ["x"]}, ENV)
    all_texts = [t for row in _table_texts(tbl) for t in row]
    assert "{% for item in items %}" not in all_texts
    assert "{% endfor %}" not in all_texts


def test_table_for_loop_row_formatting_preserved():
    """Cloned rows retain the structure of the template row."""
    # Add a trPr to the template row
    tbl = _table(
        _row(_cell("{% for item in items %}")),
        _row(_cell("{{ item }}")),
        _row(_cell("{% endfor %}")),
    )
    # Add row properties to the template row (second row)
    template_row = tbl.findall(W_TR)[1]
    tr_pr = etree.SubElement(template_row, qn("trPr"))
    cant_split = etree.SubElement(tr_pr, qn("cantSplit"))

    process_table(tbl, {"items": ["a", "b"]}, ENV)

    for row in tbl.findall(W_TR):
        assert row.find(qn("trPr")) is not None


def test_static_table_unchanged():
    """A table without {% for %} is not modified structurally."""
    tbl = _table(
        _row(_cell("Name"), _cell("Value")),
        _row(_cell("Alice"), _cell("100")),
    )
    original_row_count = len(tbl.findall(W_TR))
    process_table(tbl, {}, ENV)
    assert len(tbl.findall(W_TR)) == original_row_count


def test_table_with_if_inside_for():
    """{% if %} inside a table for loop row works correctly."""
    tbl = _table(
        _row(_cell("{% for item in items %}")),
        _row(
            _cell("{% if item.show %}visible{% endif %}"),
            _cell("{{ item.name }}"),
        ),
        _row(_cell("{% endfor %}")),
    )
    items = [
        {"show": True, "name": "Alice"},
        {"show": False, "name": "Bob"},
    ]
    process_table(tbl, {"items": items}, ENV)
    texts = _table_texts(tbl)
    assert len(texts) == 2
    # Alice row should have "visible"
    assert "visible" in texts[0][0]
    # Bob row: if False → empty
    assert "visible" not in texts[1][0]


def test_paragraph_for_loop_not_confused_with_table_for():
    """A paragraph for loop (not in first cell) is handled at cell level."""
    # The {% for %} is in a regular cell's paragraph (not the first cell's first para
    # acting as a row-level marker). If the table has a header row first, the for loop
    # in the second row is detected as a table-row loop only if it's in the first cell.
    # Here we create a table where the first row has a header (non-marker),
    # and the second row has the for loop.
    tbl = _table(
        _row(_cell("Header")),
        _row(_cell("{% for item in items %}")),
        _row(_cell("{{ item }}")),
        _row(_cell("{% endfor %}")),
    )
    process_table(tbl, {"items": ["x", "y"]}, ENV)
    # The for loop rows should be expanded (2 body rows), header preserved
    texts = _table_texts(tbl)
    flat = [t for row in texts for t in row]
    assert "Header" in flat
    assert "x" in flat
    assert "y" in flat


# ── Additional edge cases for coverage ────────────────────────────────────────

def test_first_cell_first_para_no_cells():
    """Row with no cells: _first_cell_first_para returns None (line 22)."""
    from wordforge.xml.tables import _first_cell_first_para

    row = etree.Element(W_TR, nsmap={"w": W})  # No cells
    assert _first_cell_first_para(row) is None


def test_row_marker_cell_no_paragraph():
    """Cell with no paragraph: _row_marker returns None (line 32)."""
    from wordforge.xml.tables import _row_marker

    tc = etree.Element(W_TC, nsmap={"w": W})  # No paragraph
    row = etree.Element(W_TR, nsmap={"w": W})
    row.append(tc)
    assert _row_marker(row) is None


def test_table_for_loop_with_tblpr_and_tblgrid():
    """Table with tblPr/tblGrid: rows are inserted after those elements (lines 95-100)."""
    tbl = etree.Element(qn("tbl"), nsmap={"w": W})
    # Add tblPr and tblGrid before rows (common in real Word documents)
    tbl_pr = etree.SubElement(tbl, qn("tblPr"))
    tbl_grid = etree.SubElement(tbl, qn("tblGrid"))
    # Add for loop rows
    tbl.append(_row(_cell("{% for item in items %}")))
    tbl.append(_row(_cell("{{ item }}")))
    tbl.append(_row(_cell("{% endfor %}")))

    process_table(tbl, {"items": ["x", "y"]}, ENV)

    rows = tbl.findall(W_TR)
    assert len(rows) == 2
    texts = [_cell_text(tc) for row in rows for tc in row.findall(W_TC)]
    assert "x" in texts
    assert "y" in texts
    # tblPr and tblGrid should still be present and first
    children = list(tbl)
    assert children[0].tag == qn("tblPr")
    assert children[1].tag == qn("tblGrid")


def test_collect_for_body_rows_depth_tracking():
    """_collect_for_body_rows tracks depth for nested markers (lines 131-137).

    Depth increments when an inner for/if marker row is encountered (lines 131-133),
    and decrements when the matching endfor/endif row is encountered (lines 135-137).
    This ensures the outer {% endfor %} is correctly identified even when inner
    marker rows appear within the body.
    """
    from wordforge.xml.tables import _collect_for_body_rows

    # Build a list of rows:
    #   rows[0] = outer for marker
    #   rows[1] = inner if marker     → depth increments to 1 (lines 131-133)
    #   rows[2] = content row
    #   rows[3] = inner endif marker  → depth decrements to 0 (lines 135-137)
    #   rows[4] = outer endfor        → depth==0, match found
    rows = [
        _row(_cell("{% for outer in items %}")),
        _row(_cell("{% if True %}")),    # nested marker → depth=1
        _row(_cell("content")),
        _row(_cell("{% endif %}")),      # close nested → depth=0
        _row(_cell("{% endfor %}")),     # outer endfor → match
    ]
    body, end_idx = _collect_for_body_rows(rows, 0)

    # The body should contain 3 rows (inner if, content, inner endif)
    assert len(body) == 3
    # end_idx should point to the outer endfor row (index 4)
    assert end_idx == 4


def test_unclosed_table_for_raises_block_error():
    """Table for loop without {% endfor %} raises BlockError (line 144)."""
    tbl = _table(
        _row(_cell("{% for item in items %}")),
        _row(_cell("{{ item }}")),
        # Missing {% endfor %}
    )
    with pytest.raises(BlockError):
        process_table(tbl, {"items": ["a"]}, ENV)


def test_table_for_loop_tblpr_followed_by_other_element():
    """break in tblPr/tblGrid scanning fires when a non-standard child follows (line 99)."""
    tbl = etree.Element(qn("tbl"), nsmap={"w": W})
    # tblPr first, then something that is NOT tblPr or tblGrid
    etree.SubElement(tbl, qn("tblPr"))
    etree.SubElement(tbl, qn("tblCaption"))  # triggers the break at line 99
    tbl.append(_row(_cell("{% for item in items %}")))
    tbl.append(_row(_cell("{{ item }}")))
    tbl.append(_row(_cell("{% endfor %}")))

    process_table(tbl, {"items": ["a", "b"]}, ENV)

    rows = tbl.findall(W_TR)
    assert len(rows) == 2
    texts = [_cell_text(tc) for row in rows for tc in row.findall(W_TC)]
    assert "a" in texts
    assert "b" in texts
    # tblPr must still be the first child
    assert list(tbl)[0].tag == qn("tblPr")


def test_collect_for_body_rows_stray_endif():
    """Stray {% endif %} at depth 0 inside a table for body uses else clause (lines 141-142)."""
    from wordforge.xml.tables import _collect_for_body_rows

    # rows[0] = for marker (start_idx=0)
    # rows[1] = stray {% endif %} at depth 0 → else branch (lines 141-142)
    # rows[2] = content row
    # rows[3] = {% endfor %} → match
    rows = [
        _row(_cell("{% for item in items %}")),
        _row(_cell("{% endif %}")),   # stray: no matching {% if %} → else clause
        _row(_cell("{{ item }}")),
        _row(_cell("{% endfor %}")),
    ]
    body, end_idx = _collect_for_body_rows(rows, 0)

    # stray endif + content row should both be in body
    assert len(body) == 2
    assert end_idx == 3
