"""Tests for Pass 1: multi-paragraph if/for block processing."""

import pytest
from lxml import etree

from wordforge.exceptions import BlockError
from wordforge.jinja_env import make_env
from wordforge.xml.blocks import (
    _collect_for_body,
    _collect_if_branches,
    _get_marker,
    eval_condition,
    eval_iterable,
    process_elements,
)
from wordforge.xml.ns import W, W_P, W_R, W_T, qn

ENV = make_env()


# ── Helpers ───────────────────────────────────────────────────────────────────

def _para(text: str) -> etree._Element:
    para = etree.Element(W_P, nsmap={"w": W})
    r = etree.SubElement(para, W_R)
    t = etree.SubElement(r, W_T)
    t.text = text
    return para


def _texts(elements: list) -> list[str]:
    result = []
    for elem in elements:
        for t in elem.iter(W_T):
            result.append(t.text or "")
    return result


# ── Marker detection ──────────────────────────────────────────────────────────

def test_marker_if():
    assert _get_marker(_para("{% if x %}")) == ("if", "x")


def test_marker_elif():
    assert _get_marker(_para("{% elif x > 0 %}")) == ("elif", "x > 0")


def test_marker_else():
    assert _get_marker(_para("{% else %}")) == ("else", "")


def test_marker_endif():
    assert _get_marker(_para("{% endif %}")) == ("endif", "")


def test_marker_for():
    assert _get_marker(_para("{% for item in items %}")) == ("for", "item in items")


def test_marker_endfor():
    assert _get_marker(_para("{% endfor %}")) == ("endfor", "")


def test_non_marker_returns_none():
    assert _get_marker(_para("Hello world")) is None
    assert _get_marker(_para("{{ name }}")) is None


def test_whitespace_trimming_variant():
    """Both {%- -%} and {% %} are detected."""
    assert _get_marker(_para("{%- if x -%}")) == ("if", "x")


# ── Condition evaluation ──────────────────────────────────────────────────────

def test_eval_condition_true():
    assert eval_condition(ENV, "True", {}) is True


def test_eval_condition_false():
    assert eval_condition(ENV, "False", {}) is False


def test_eval_condition_with_context():
    assert eval_condition(ENV, "salary > 50000", {"salary": 60000}) is True
    assert eval_condition(ENV, "salary > 50000", {"salary": 40000}) is False


# ── if processing ─────────────────────────────────────────────────────────────

def test_if_true_branch_kept():
    elems = [
        _para("{% if True %}"),
        _para("kept"),
        _para("{% endif %}"),
    ]
    result = process_elements(elems, {}, ENV)
    assert _texts(result) == ["kept"]


def test_if_false_branch_removed():
    elems = [
        _para("{% if False %}"),
        _para("removed"),
        _para("{% endif %}"),
    ]
    result = process_elements(elems, {}, ENV)
    assert result == []


def test_if_else_true():
    elems = [
        _para("{% if True %}"),
        _para("yes"),
        _para("{% else %}"),
        _para("no"),
        _para("{% endif %}"),
    ]
    result = process_elements(elems, {}, ENV)
    assert _texts(result) == ["yes"]


def test_if_else_false():
    elems = [
        _para("{% if False %}"),
        _para("yes"),
        _para("{% else %}"),
        _para("no"),
        _para("{% endif %}"),
    ]
    result = process_elements(elems, {}, ENV)
    assert _texts(result) == ["no"]


def test_if_elif_first_branch():
    elems = [
        _para("{% if x == 1 %}"),
        _para("one"),
        _para("{% elif x == 2 %}"),
        _para("two"),
        _para("{% else %}"),
        _para("other"),
        _para("{% endif %}"),
    ]
    result = process_elements(elems, {"x": 1}, ENV)
    assert _texts(result) == ["one"]


def test_if_elif_second_branch():
    elems = [
        _para("{% if x == 1 %}"),
        _para("one"),
        _para("{% elif x == 2 %}"),
        _para("two"),
        _para("{% else %}"),
        _para("other"),
        _para("{% endif %}"),
    ]
    result = process_elements(elems, {"x": 2}, ENV)
    assert _texts(result) == ["two"]


def test_if_elif_else_fallthrough():
    elems = [
        _para("{% if x == 1 %}"),
        _para("one"),
        _para("{% elif x == 2 %}"),
        _para("two"),
        _para("{% else %}"),
        _para("other"),
        _para("{% endif %}"),
    ]
    result = process_elements(elems, {"x": 99}, ENV)
    assert _texts(result) == ["other"]


def test_nested_if_inside_if():
    elems = [
        _para("{% if outer %}"),
        _para("{% if inner %}"),
        _para("both"),
        _para("{% endif %}"),
        _para("{% endif %}"),
    ]
    result = process_elements(elems, {"outer": True, "inner": True}, ENV)
    assert _texts(result) == ["both"]


def test_if_markers_removed_from_output():
    elems = [
        _para("before"),
        _para("{% if True %}"),
        _para("middle"),
        _para("{% endif %}"),
        _para("after"),
    ]
    result = process_elements(elems, {}, ENV)
    texts = _texts(result)
    assert "{% if True %}" not in texts
    assert "{% endif %}" not in texts
    assert "before" in texts
    assert "middle" in texts
    assert "after" in texts


def test_if_empty_branch():
    """{% if True %}{% endif %} → zero body paragraphs."""
    elems = [
        _para("{% if True %}"),
        _para("{% endif %}"),
    ]
    result = process_elements(elems, {}, ENV)
    assert result == []


# ── for processing ────────────────────────────────────────────────────────────

def test_for_empty_list_removes_body():
    elems = [
        _para("{% for item in items %}"),
        _para("- {{ item }}"),
        _para("{% endfor %}"),
    ]
    result = process_elements(elems, {"items": []}, ENV)
    assert result == []


def test_for_single_item():
    elems = [
        _para("{% for item in items %}"),
        _para("{{ item }}"),
        _para("{% endfor %}"),
    ]
    result = process_elements(elems, {"items": ["hello"]}, ENV)
    assert _texts(result) == ["hello"]


def test_for_multiple_items_cloned():
    elems = [
        _para("{% for item in items %}"),
        _para("{{ item }}"),
        _para("{% endfor %}"),
    ]
    result = process_elements(elems, {"items": ["a", "b", "c"]}, ENV)
    assert _texts(result) == ["a", "b", "c"]


def test_for_loop_variable_in_scope():
    elems = [
        _para("{% for employee in employees %}"),
        _para("Name: {{ employee.name }}"),
        _para("{% endfor %}"),
    ]
    ctx = {"employees": [{"name": "Alice"}, {"name": "Bob"}]}
    result = process_elements(elems, ctx, ENV)
    texts = _texts(result)
    assert "Name: Alice" in texts
    assert "Name: Bob" in texts


def test_for_endfor_markers_removed():
    elems = [
        _para("{% for item in items %}"),
        _para("{{ item }}"),
        _para("{% endfor %}"),
    ]
    result = process_elements(elems, {"items": ["x"]}, ENV)
    texts = _texts(result)
    assert "{% for item in items %}" not in texts
    assert "{% endfor %}" not in texts


def test_nested_for_inside_for():
    elems = [
        _para("{% for group in groups %}"),
        _para("{% for item in group %}"),
        _para("{{ item }}"),
        _para("{% endfor %}"),
        _para("{% endfor %}"),
    ]
    ctx = {"groups": [["a", "b"], ["c"]]}
    result = process_elements(elems, ctx, ENV)
    assert _texts(result) == ["a", "b", "c"]


def test_if_inside_for():
    elems = [
        _para("{% for item in items %}"),
        _para("{% if item > 2 %}"),
        _para("big: {{ item }}"),
        _para("{% endif %}"),
        _para("{% endfor %}"),
    ]
    result = process_elements(elems, {"items": [1, 2, 3, 4]}, ENV)
    texts = _texts(result)
    assert "big: 3" in texts
    assert "big: 4" in texts
    assert "big: 1" not in texts


def test_for_inside_if():
    elems = [
        _para("{% if show %}"),
        _para("{% for item in items %}"),
        _para("{{ item }}"),
        _para("{% endfor %}"),
        _para("{% endif %}"),
    ]
    result = process_elements(elems, {"show": True, "items": ["x", "y"]}, ENV)
    assert _texts(result) == ["x", "y"]


# ── Error cases ───────────────────────────────────────────────────────────────

def test_unclosed_if_raises_block_error():
    elems = [
        _para("{% if True %}"),
        _para("body"),
        # Missing {% endif %}
    ]
    with pytest.raises(BlockError, match="if"):
        process_elements(elems, {}, ENV)


def test_unclosed_for_raises_block_error():
    elems = [
        _para("{% for item in items %}"),
        _para("{{ item }}"),
        # Missing {% endfor %}
    ]
    with pytest.raises(BlockError, match="for"):
        process_elements(elems, {"items": [1]}, ENV)


def test_block_condition_jinja2_expression():
    """{% if salary > 50000 %} with numeric comparison."""
    elems = [
        _para("{% if salary > 50000 %}"),
        _para("high"),
        _para("{% else %}"),
        _para("low"),
        _para("{% endif %}"),
    ]
    assert _texts(process_elements(elems, {"salary": 60000}, ENV)) == ["high"]
    assert _texts(process_elements(elems, {"salary": 40000}, ENV)) == ["low"]


def test_block_with_filter_expression():
    """{% if name | length > 3 %} using a Jinja2 filter."""
    elems = [
        _para("{% if name | length > 3 %}"),
        _para("long"),
        _para("{% else %}"),
        _para("short"),
        _para("{% endif %}"),
    ]
    assert _texts(process_elements(elems, {"name": "Alice"}, ENV)) == ["long"]
    assert _texts(process_elements(elems, {"name": "Al"}, ENV)) == ["short"]


# ── Additional edge cases for coverage ────────────────────────────────────────

def test_marker_paragraph_with_multiple_block_tags():
    """Paragraph whose text contains multiple block tags (embedded %}) is not a marker (line 49)."""
    # The text "{% if True %}yes{% endif %}" has an embedded %} after "True"
    para = _para("{% if True %}yes{% endif %}")
    assert _get_marker(para) is None


def test_marker_empty_block_tag():
    """Paragraph with empty block tag {%  %} is not a marker (line 49)."""
    para = _para("{%  %}")
    assert _get_marker(para) is None


def test_marker_unknown_tag():
    """Paragraph with unknown block keyword (e.g. include) is not a marker (line 52)."""
    para = _para("{% include 'template.html' %}")
    assert _get_marker(para) is None


def test_eval_condition_raises_on_error():
    """eval_condition with bad expression raises RenderError (lines 63-64)."""
    from wordforge.exceptions import RenderError
    with pytest.raises(RenderError):
        eval_condition(ENV, "!@#invalid syntax", {})


def test_eval_iterable_none_value():
    """eval_iterable with expression returning None returns empty list (line 85)."""
    result = eval_iterable(ENV, "none_val", {"none_val": None})
    assert result == []


def test_eval_iterable_undefined_value():
    """eval_iterable with undefined variable returns empty list (line 88)."""
    result = eval_iterable(ENV, "undefined_var", {})
    assert result == []


def test_eval_iterable_error():
    """eval_iterable with expression that raises an error raises RenderError (lines 80-81)."""
    from wordforge.exceptions import RenderError
    with pytest.raises(RenderError):
        eval_iterable(ENV, "1/0", {})


def test_invalid_for_expression_raises():
    """_parse_for_expr with expression missing 'in' raises BlockError (line 97)."""
    from wordforge.xml.blocks import _parse_for_expr
    with pytest.raises(BlockError) as exc_info:
        _parse_for_expr("not a valid for expression")
    assert "Invalid for expression" in str(exc_info.value)


def test_stray_marker_at_top_level_skipped():
    """Stray {% endif %} at top level is silently skipped (line 158)."""
    elems = [
        _para("hello"),
        _para("{% endif %}"),  # No matching if — stray
        _para("world"),
    ]
    result = process_elements(elems, {}, ENV)
    texts = _texts(result)
    assert "hello" in texts
    assert "world" in texts


def test_stray_endfor_inside_if_block():
    """{% endfor %} inside an {% if %} body at depth 0 is treated as body content (lines 215-216)."""
    elems = [
        _para("{% if True %}"),
        _para("content"),
        _para("{% endfor %}"),  # Stray — no matching for at depth 0
        _para("{% endif %}"),
    ]
    result = process_elements(elems, {}, ENV)
    texts = _texts(result)
    assert "content" in texts


def test_mismatched_tags_raises_block_error():
    """{% for %}...{% endif %} (no endfor) raises BlockError (lines 276-277)."""
    # The stray {% endif %} inside the for body hits the else clause (line 276-277),
    # then the loop ends without finding {% endfor %} → BlockError.
    elems = [
        _para("{% for item in items %}"),
        _para("{{ item }}"),
        _para("{% endif %}"),  # Mismatched — should be endfor
    ]
    with pytest.raises(BlockError):
        process_elements(elems, {"items": ["a"]}, ENV)
