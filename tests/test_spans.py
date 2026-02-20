"""Tests for Pass 2: span extraction, Jinja2 rendering, and run reconstruction."""

import pytest
from lxml import etree

from wordforge.jinja_env import make_env
from wordforge.xml.ns import W, W_BR, W_P, W_PPR, W_R, W_RPR, W_T, XML_SPACE, qn
from wordforge.xml.span import (
    Anchor,
    TextSpan,
    _merge_spans,
    extract_spans,
    render_paragraph,
)

W_HYPERLINK = qn("hyperlink")


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_run(text: str, bold: bool = False) -> etree._Element:
    run = etree.Element(W_R, nsmap={"w": W})
    if bold:
        rpr = etree.SubElement(run, W_RPR)
        etree.SubElement(rpr, qn("b"))
    t = etree.SubElement(run, W_T)
    t.text = text
    return run


def _make_para(*runs: etree._Element) -> etree._Element:
    para = etree.Element(W_P, nsmap={"w": W})
    for r in runs:
        para.append(r)
    return para


def _para_text(para: etree._Element) -> str:
    return "".join(t.text or "" for t in para.iter(W_T))


ENV = make_env()


# ── Extraction tests ──────────────────────────────────────────────────────────

def test_single_run_no_formatting():
    para = _make_para(_make_run("hello"))
    spans = extract_spans(para)
    assert len(spans) == 1
    assert isinstance(spans[0], TextSpan)
    assert spans[0].text == "hello"
    assert spans[0].fmt is None


def test_single_run_with_formatting():
    para = _make_para(_make_run("world", bold=True))
    spans = extract_spans(para)
    assert len(spans) == 1
    span = spans[0]
    assert isinstance(span, TextSpan)
    assert span.text == "world"
    assert span.fmt is not None  # has serialised rPr


def test_two_runs_same_formatting_merged():
    para = _make_para(_make_run("foo"), _make_run("bar"))
    spans = extract_spans(para)
    # Both have no formatting (None) → should merge
    assert len(spans) == 1
    assert spans[0].text == "foobar"


def test_two_runs_different_formatting_not_merged():
    para = _make_para(_make_run("bold", bold=True), _make_run(" normal"))
    spans = extract_spans(para)
    assert len(spans) == 2
    assert spans[0].text == "bold"
    assert spans[1].text == " normal"
    assert spans[0].fmt != spans[1].fmt


def test_three_runs_tag_split_across_all():
    """{{ + variable + }} across 3 runs must be merged before rendering."""
    para = _make_para(
        _make_run("{{"),
        _make_run(" name "),
        _make_run("}}"),
    )
    spans = extract_spans(para)
    # All three have the same (None) formatting, merged into one
    assert len(spans) == 1
    assert "{{" in spans[0].text
    assert "}}" in spans[0].text


def test_tag_split_at_underscore():
    """{{ bonus_ + value }} across two runs."""
    para = _make_para(_make_run("{{ bonus_"), _make_run("value }}"))
    spans = extract_spans(para)
    assert len(spans) == 1
    assert "{{ bonus_value }}" == spans[0].text


def test_tag_split_at_opening_brace():
    """{ + {tag}} across two runs."""
    para = _make_para(_make_run("{"), _make_run("{tag}}"))
    spans = extract_spans(para)
    assert len(spans) == 1
    assert "{{tag}}" == spans[0].text


def test_tag_split_at_closing_brace():
    """{{tag} + } across two runs."""
    para = _make_para(_make_run("{{tag}"), _make_run("}"))
    spans = extract_spans(para)
    assert len(spans) == 1
    assert "{{tag}}" == spans[0].text


def test_anchor_preserves_position():
    """A bookmark between runs becomes an Anchor in the right position."""
    para = etree.Element(W_P, nsmap={"w": W})
    para.append(_make_run("before"))
    bk = etree.SubElement(para, qn("bookmarkStart"))
    bk.set(qn("id"), "1")
    bk.set(qn("name"), "bk")
    para.append(_make_run("after"))

    spans = extract_spans(para)
    types = [type(s).__name__ for s in spans]
    assert "Anchor" in types


def test_br_inside_run_preserved():
    """<w:br/> inside a run becomes an Anchor."""
    run = etree.Element(W_R, nsmap={"w": W})
    t1 = etree.SubElement(run, W_T)
    t1.text = "line1"
    etree.SubElement(run, W_BR)
    t2 = etree.SubElement(run, W_T)
    t2.text = "line2"

    para = _make_para(run)
    spans = extract_spans(para)

    anchor_count = sum(1 for s in spans if isinstance(s, Anchor))
    assert anchor_count >= 1


def test_tab_inside_run_preserved():
    """<w:tab/> inside a run becomes an Anchor."""
    run = etree.Element(W_R, nsmap={"w": W})
    t1 = etree.SubElement(run, W_T)
    t1.text = "before"
    tab = etree.SubElement(run, qn("tab"))
    t2 = etree.SubElement(run, W_T)
    t2.text = "after"

    para = _make_para(run)
    spans = extract_spans(para)

    anchor_count = sum(1 for s in spans if isinstance(s, Anchor))
    assert anchor_count >= 1


def test_hyperlink_text_extracted():
    """Text inside <w:hyperlink> is extracted as spans."""
    para = etree.Element(W_P, nsmap={"w": W})
    hl = etree.SubElement(para, W_HYPERLINK)
    r = etree.SubElement(hl, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "click here"

    spans = extract_spans(para)
    # Should contain a HyperlinkSpan with text "click here"
    from wordforge.xml.span import HyperlinkSpan
    hl_spans = [s for s in spans if isinstance(s, HyperlinkSpan)]
    assert hl_spans
    inner_text = "".join(
        s.text for s in hl_spans[0].spans if isinstance(s, TextSpan)
    )
    assert inner_text == "click here"


# ── Rendering tests ───────────────────────────────────────────────────────────

def test_reconstruction_roundtrip_no_template():
    """A static paragraph with no {{ }} is unchanged."""
    para = _make_para(_make_run("static text"))
    render_paragraph(para, ENV, {})
    assert _para_text(para) == "static text"


def test_reconstruction_with_substitution():
    """{{ name }} is replaced with the context value."""
    para = _make_para(_make_run("Hello {{ name }}!"))
    render_paragraph(para, ENV, {"name": "Alice"})
    assert _para_text(para) == "Hello Alice!"


def test_substitution_inherits_formatting():
    """Bold {{ name }} renders the value in bold."""
    para = _make_para(_make_run("{{ name }}", bold=True))
    render_paragraph(para, ENV, {"name": "Bob"})

    run = para.find(W_R)
    assert run is not None
    rpr = run.find(W_RPR)
    assert rpr is not None
    assert rpr.find(qn("b")) is not None
    assert _para_text(para) == "Bob"


def test_substitution_across_format_boundary():
    """{{ name }} straddles a bold/normal boundary — uses fmt of opening {{ span."""
    para = _make_para(
        _make_run("{{ na", bold=True),
        _make_run("me }}"),  # closing brace is in normal run
    )
    render_paragraph(para, ENV, {"name": "Carol"})
    text = _para_text(para)
    assert text == "Carol"


def test_empty_substitution():
    """{{ "" }} or missing-value renders as empty text, not omitted."""
    para = _make_para(_make_run("{{ val }}"))
    render_paragraph(para, make_env(), {"val": ""})
    assert _para_text(para) == ""


def test_xml_special_chars_escaped():
    """Values containing < > & are safely embedded in XML."""
    para = _make_para(_make_run("{{ val }}"))
    render_paragraph(para, ENV, {"val": "<b>hello & world</b>"})
    text = _para_text(para)
    assert "<b>" in text  # lxml returns actual chars from .text


def test_unicode_in_value():
    para = _make_para(_make_run("{{ greeting }}"))
    render_paragraph(para, ENV, {"greeting": "こんにちは"})
    assert _para_text(para) == "こんにちは"


def test_unicode_in_tag_name():
    """A tag name with underscores parses correctly."""
    para = _make_para(_make_run("{{ first_name }}"))
    render_paragraph(para, ENV, {"first_name": "José"})
    assert _para_text(para) == "José"


def test_multiple_tags_in_one_paragraph():
    """Dear {{ first }}, your salary is {{ salary }}"""
    para = _make_para(_make_run("Dear {{ first }}, your salary is {{ salary }}"))
    render_paragraph(para, ENV, {"first": "Dan", "salary": "50000"})
    assert _para_text(para) == "Dear Dan, your salary is 50000"


def test_adjacent_tags():
    """{{ a }}{{ b }} with no separator."""
    para = _make_para(_make_run("{{ a }}{{ b }}"))
    render_paragraph(para, ENV, {"a": "foo", "b": "bar"})
    assert _para_text(para) == "foobar"


def test_hot_path_no_brace_skips_processing():
    """Paragraphs without '{' in their text are left completely untouched."""
    para = _make_para(_make_run("plain text"))
    original_xml = etree.tostring(para)
    render_paragraph(para, ENV, {"name": "ignored"})
    assert etree.tostring(para) == original_xml


# ── Additional edge cases for coverage ────────────────────────────────────────

def test_textspan_equality():
    """TextSpan.__eq__ compares text and fmt (lines 52-54)."""
    span1 = TextSpan("hello", None)
    span2 = TextSpan("hello", None)
    span3 = TextSpan("world", None)
    assert span1 == span2
    assert span1 != span3
    # Non-TextSpan comparison returns NotImplemented → Python falls back to is
    assert span1 != "not a textspan"


def test_paragraph_with_ppr_skipped():
    """pPr element inside a paragraph is skipped during span extraction (line 82)."""
    para = etree.Element(W_P, nsmap={"w": W})
    ppr = etree.SubElement(para, W_PPR)
    para.append(_make_run("hello"))

    spans = extract_spans(para)
    assert len(spans) == 1
    assert spans[0].text == "hello"


def test_hyperlink_with_non_run_child():
    """Non-run children inside a hyperlink become Anchors (line 146)."""
    para = etree.Element(W_P, nsmap={"w": W})
    hl = etree.SubElement(para, W_HYPERLINK)
    # Add a bookmark (non-run) inside the hyperlink
    bk = etree.SubElement(hl, qn("bookmarkStart"))
    bk.set(qn("id"), "1")
    bk.set(qn("name"), "bk")
    # Also add a normal run
    r = etree.SubElement(hl, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "link text"

    spans = extract_spans(para)
    from wordforge.xml.span import HyperlinkSpan, Anchor
    hl_spans = [s for s in spans if isinstance(s, HyperlinkSpan)]
    assert len(hl_spans) == 1
    anchor_count = sum(1 for s in hl_spans[0].spans if isinstance(s, Anchor))
    assert anchor_count >= 1


def test_render_hyperlink_with_template_tag():
    """Hyperlink containing a template tag is rendered correctly (lines 186-192, 314-318, 349-350)."""
    para = etree.Element(W_P, nsmap={"w": W})
    hl = etree.SubElement(para, W_HYPERLINK)
    # Add a bookmark anchor inside the hyperlink (to cover line 349)
    bk = etree.SubElement(hl, qn("bookmarkStart"))
    bk.set(qn("id"), "1")
    bk.set(qn("name"), "bk")
    r = etree.SubElement(hl, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "{{ link_text }}"

    render_paragraph(para, ENV, {"link_text": "Click here"})

    hl_text = "".join(t.text or "" for t in para.iter(W_T))
    assert hl_text == "Click here"


def test_render_span_group_no_braces_via_anchor():
    """Span group with no '{' returns unchanged (line 218 via anchor separation)."""
    para = etree.Element(W_P, nsmap={"w": W})
    para.append(_make_run("plain text"))
    # Anchor between two text groups
    bk = etree.SubElement(para, qn("bookmarkStart"))
    bk.set(qn("id"), "1")
    bk.set(qn("name"), "bk")
    para.append(_make_run("{{ name }}"))

    render_paragraph(para, ENV, {"name": "World"})
    full_text = "".join(t.text or "" for t in para.iter(W_T))
    assert "plain text" in full_text
    assert "World" in full_text


def test_render_inline_block_tag():
    """Inline {% %} tags within a paragraph are rendered via Jinja2 (lines 226-229)."""
    para = _make_para(_make_run("{% if True %}yes{% else %}no{% endif %}"))
    render_paragraph(para, ENV, {})
    assert _para_text(para) == "yes"


def test_render_unclosed_brace():
    """Text with single braces but no Jinja2 tokens is passed through (lines 245-251)."""
    para = _make_para(_make_run("{name}"))
    render_paragraph(para, ENV, {"name": "ignored"})
    # Single braces are not Jinja2 tokens; no substitution occurs
    assert _para_text(para) == "{name}"


def test_render_expression_error_fallback():
    """Non-Jinja2 exception in token evaluation falls back to raw content (lines 265-266)."""
    # {{ 1/0 }} raises ZeroDivisionError which is caught by the bare except
    para = _make_para(_make_run("{{ 1/0 }}"))
    render_paragraph(para, ENV, {})
    # The fallback returns the original token text unchanged
    assert "1/0" in _para_text(para)


def test_merge_adjacent_runs_direct():
    """_merge_adjacent_runs merges two adjacent runs with identical rPr (lines 358-378)."""
    from wordforge.xml.span import _merge_adjacent_runs

    para = etree.Element(W_P, nsmap={"w": W})
    run1 = etree.SubElement(para, W_R)
    t1 = etree.SubElement(run1, W_T)
    t1.text = "hello "
    run2 = etree.SubElement(para, W_R)
    t2 = etree.SubElement(run2, W_T)
    t2.text = "world"

    _merge_adjacent_runs(para)

    runs = list(para.findall(W_R))
    assert len(runs) == 1
    assert runs[0].find(W_T).text == "hello world"


def test_merge_adjacent_runs_run_without_t():
    """_merge_adjacent_runs handles run with no <w:t> (lines 370-371)."""
    from wordforge.xml.span import _merge_adjacent_runs

    para = etree.Element(W_P, nsmap={"w": W})
    run1 = etree.SubElement(para, W_R)
    # run1 has NO <w:t> element (edge case)
    run2 = etree.SubElement(para, W_R)
    t2 = etree.SubElement(run2, W_T)
    t2.text = "text"

    _merge_adjacent_runs(para)

    runs = list(para.findall(W_R))
    assert len(runs) == 1
    assert runs[0].find(W_T).text == "text"


def test_render_block_tag_exception_fallback():
    """{% %} block that raises a generic Exception falls back to raw text (lines 228-229)."""
    # {% set x = 1/0 %} raises ZeroDivisionError during render, which is not a
    # WordforgeError or UndefinedError, so the bare except catches it and returns
    # the original merged text unchanged.
    para = _make_para(_make_run("{% set x = 1/0 %}result"))
    render_paragraph(para, ENV, {})
    # Fallback: the original text is returned as-is
    assert "1/0" in _para_text(para)


def test_render_block_tag_wordforge_error_reraises():
    """{% %} block raising WordforgeError/UndefinedError re-raises (line 227)."""
    from wordforge.exceptions import MissingVariableError

    strict_env = make_env(strict=True)
    # With a strict env, accessing an undefined variable in {% if %} raises
    # MissingVariableError (a WordforgeError subclass) → re-raised at line 227.
    para = _make_para(_make_run("{% if missing_var %}yes{% endif %}"))
    with pytest.raises(MissingVariableError):
        render_paragraph(para, strict_env, {})


def test_make_run_sets_xml_space_preserve_for_whitespace():
    """_make_run sets xml:space=preserve when rendered text has leading/trailing space (line 334)."""
    # "  {{ name }}  " → renders to "  Alice  " which has whitespace
    para = _make_para(_make_run("  {{ name }}  "))
    render_paragraph(para, ENV, {"name": "Alice"})
    assert _para_text(para) == "  Alice  "
    # The run's <w:t> must have xml:space=preserve
    from wordforge.xml.ns import XML_SPACE
    run = para.find(W_R)
    assert run is not None
    assert run.find(W_T).get(XML_SPACE) == "preserve"


def test_merge_adjacent_runs_sets_preserve_for_whitespace():
    """_merge_adjacent_runs sets xml:space=preserve when merged text has leading/trailing whitespace (line 374)."""
    from wordforge.xml.span import _merge_adjacent_runs
    from wordforge.xml.ns import XML_SPACE

    para = etree.Element(W_P, nsmap={"w": W})
    run1 = etree.SubElement(para, W_R)
    t1 = etree.SubElement(run1, W_T)
    t1.text = " hello"   # leading space
    run2 = etree.SubElement(para, W_R)
    t2 = etree.SubElement(run2, W_T)
    t2.text = "world"

    _merge_adjacent_runs(para)

    runs = list(para.findall(W_R))
    assert len(runs) == 1
    merged_t = runs[0].find(W_T)
    assert merged_t.text == " helloworld"
    assert merged_t.get(XML_SPACE) == "preserve"
