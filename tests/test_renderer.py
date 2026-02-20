"""Tests for the full rendering pipeline."""

import io
import zipfile

import pytest
from lxml import etree

import wordforge
from tests.helpers.docx_builder import (
    extract_table_text,
    extract_text,
    make_docx,
    make_docx_with_header,
    make_docx_with_prooferr,
    make_docx_with_sdt,
    make_docx_with_tracked_changes,
    make_table_docx,
)
from wordforge.exceptions import MissingVariableError


# ── Basic rendering ───────────────────────────────────────────────────────────

def test_render_empty_context():
    """Rendering with no context and no tags returns a valid docx."""
    docx = make_docx(["Hello world"])
    result = wordforge.render(docx, {})
    assert isinstance(result, bytes)
    assert extract_text(result) == ["Hello world"]


def test_render_simple_substitution():
    docx = make_docx(["Hello {{ name }}!"])
    result = wordforge.render(docx, {"name": "Alice"})
    assert extract_text(result) == ["Hello Alice!"]


def test_render_all_variables_substituted():
    docx = make_docx(["Dear {{ first }} {{ last }},", "Your ref is {{ ref }}."])
    result = wordforge.render(docx, {"first": "John", "last": "Doe", "ref": "ABC123"})
    texts = extract_text(result)
    assert "Dear John Doe," in texts
    assert "Your ref is ABC123." in texts


def test_render_static_document_unchanged():
    """A document with no template tags produces identical paragraph text."""
    docx = make_docx(["No tags here.", "Just plain text."])
    result = wordforge.render(docx, {})
    assert extract_text(result) == ["No tags here.", "Just plain text."]


def test_render_with_conditional_included():
    docx = make_docx([
        "{% if show %}",
        "Visible content",
        "{% endif %}",
    ])
    result = wordforge.render(docx, {"show": True})
    assert "Visible content" in extract_text(result)


def test_render_with_conditional_excluded():
    docx = make_docx([
        "{% if show %}",
        "Hidden content",
        "{% endif %}",
    ])
    result = wordforge.render(docx, {"show": False})
    assert "Hidden content" not in extract_text(result)


def test_render_with_for_loop():
    docx = make_docx([
        "Items:",
        "{% for item in items %}",
        "- {{ item }}",
        "{% endfor %}",
        "Done.",
    ])
    result = wordforge.render(docx, {"items": ["alpha", "beta", "gamma"]})
    texts = extract_text(result)
    assert "- alpha" in texts
    assert "- beta" in texts
    assert "- gamma" in texts
    assert "Items:" in texts
    assert "Done." in texts


def test_render_with_table_loop():
    docx = make_table_docx([
        ["{% for row in rows %}"],
        ["{{ row.name }}", "{{ row.value }}"],
        ["{% endfor %}"],
    ])
    rows = [{"name": "Alice", "value": "100"}, {"name": "Bob", "value": "200"}]
    result = wordforge.render(docx, {"rows": rows})
    table = extract_table_text(result)
    assert ["Alice", "100"] in table
    assert ["Bob", "200"] in table


def test_render_headers_and_footers():
    """Tags in the header part are processed."""
    docx = make_docx_with_header("Body text", "Header: {{ company }}")
    result = wordforge.render(docx, {"company": "Acme Corp"})
    # Check header was rendered (header1.xml)
    with zipfile.ZipFile(io.BytesIO(result)) as zf:
        if "word/header1.xml" in zf.namelist():
            hdr_xml = zf.read("word/header1.xml")
            hdr_root = etree.fromstring(hdr_xml)
            hdr_text = "".join(t.text or "" for t in hdr_root.iter(
                "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
            ))
            assert "Acme Corp" in hdr_text


def test_render_split_tag_repaired():
    """A tag split across multiple runs is correctly merged and rendered."""
    from tests.helpers.docx_builder import _make_run, _make_document_xml, _pack_docx
    from lxml import etree
    from wordforge.xml.ns import W, W_P, W_R, W_T, qn

    # Build a paragraph with {{ split across runs
    para = etree.Element(W_P, nsmap={"w": W})
    for part in ["{{ ", "name", " }}"]:
        r = etree.SubElement(para, W_R)
        t = etree.SubElement(r, W_T)
        t.text = part

    from tests.helpers.docx_builder import _make_document_xml, _pack_docx
    doc_xml = _make_document_xml([para])
    docx = _pack_docx(doc_xml)

    result = wordforge.render(docx, {"name": "World"})
    assert extract_text(result) == ["World"]


def test_render_content_control_tag():
    """A tag inside an SDT content control is rendered."""
    docx = make_docx_with_sdt("{{ greeting }}")
    result = wordforge.render(docx, {"greeting": "Hello!"})
    assert "Hello!" in extract_text(result)


def test_render_prooferr_between_runs():
    """A tag split by proofErr elements is rendered correctly."""
    docx = make_docx_with_prooferr(["{{ na", "me }}"])
    result = wordforge.render(docx, {"name": "Fixed"})
    assert "Fixed" in extract_text(result)


def test_render_strict_mode_missing_var():
    """Strict mode raises MissingVariableError for undefined variables."""
    docx = make_docx(["{{ undefined_var }}"])
    with pytest.raises(MissingVariableError):
        wordforge.render(docx, {}, strict=True)


def test_render_strict_mode_present_var():
    """Strict mode does not raise when all variables are provided."""
    docx = make_docx(["{{ name }}"])
    result = wordforge.render(docx, {"name": "OK"}, strict=True)
    assert extract_text(result) == ["OK"]


def test_render_jinja2_filter():
    """{{ date | date_format }} filter is applied."""
    import datetime
    docx = make_docx(["Date: {{ report_date | date_format }}"])
    result = wordforge.render(docx, {"report_date": datetime.date(2024, 3, 15)})
    texts = extract_text(result)
    assert any("15 March 2024" in t for t in texts)


def test_render_jinja2_expression():
    """{{ 'yes' if eligible else 'no' }} ternary expression."""
    docx = make_docx(["Eligible: {{ 'yes' if eligible else 'no' }}"])
    result = wordforge.render(docx, {"eligible": True})
    texts = extract_text(result)
    assert any("yes" in t for t in texts)


def test_render_jinja2_wordify_filter():
    """{{ 4 | wordify }} → 'four'."""
    docx = make_docx(["Count: {{ count | wordify }}"])
    result = wordforge.render(docx, {"count": 4})
    texts = extract_text(result)
    assert any("four" in t for t in texts)


def test_render_output_is_valid_zip():
    """Output bytes form a valid ZIP archive."""
    docx = make_docx(["{{ x }}"])
    result = wordforge.render(docx, {"x": "test"})
    assert zipfile.is_zipfile(io.BytesIO(result))


def test_render_output_xml_is_valid():
    """Output document.xml parses without error."""
    docx = make_docx(["{{ x }}"])
    result = wordforge.render(docx, {"x": "test"})
    with zipfile.ZipFile(io.BytesIO(result)) as zf:
        xml_bytes = zf.read("word/document.xml")
    root = etree.fromstring(xml_bytes)  # should not raise
    assert root is not None


def test_render_roundtrip_docx_readable():
    """Output docx is a structurally valid ZIP with parseable XML parts."""
    docx = make_docx(["Hello {{ name }}", "Second paragraph"])
    result = wordforge.render(docx, {"name": "World"})

    with zipfile.ZipFile(io.BytesIO(result)) as zf:
        names = zf.namelist()
        assert "word/document.xml" in names
        assert "[Content_Types].xml" in names
        # Every XML part must parse cleanly
        for name in names:
            if name.endswith(".xml"):
                xml_bytes = zf.read(name)
                etree.fromstring(xml_bytes)  # must not raise


def test_render_missing_var_non_strict_renders_empty():
    """In non-strict mode, undefined variables render as empty string."""
    docx = make_docx(["{{ undefined }}"])
    result = wordforge.render(docx, {}, strict=False)
    texts = extract_text(result)
    assert texts == [""]


def test_render_tracked_changes_accepted():
    """Tracked insertions are included; tracked deletions are excluded."""
    docx = make_docx_with_tracked_changes(
        ins_text="{{ name }}",
        del_text="old text",
        normal_text=" suffix",
    )
    result = wordforge.render(docx, {"name": "Alice"})
    texts = extract_text(result)
    combined = " ".join(texts)
    assert "Alice" in combined
    assert "old text" not in combined
