"""Tests for Template schema introspection."""

import pytest

from tests.helpers.docx_builder import make_docx, make_docx_with_header
from wordforge import Template


def test_variables_simple():
    docx = make_docx(["Hello {{ name }}!"])
    tmpl = Template.from_bytes(docx)
    assert "name" in tmpl.variables()


def test_variables_inside_for_loop():
    docx = make_docx([
        "{% for item in items %}",
        "{{ item.value }}",
        "{% endfor %}",
    ])
    tmpl = Template.from_bytes(docx)
    vars_ = tmpl.variables()
    assert "items" in vars_


def test_variables_inside_if_block():
    docx = make_docx([
        "{% if show %}",
        "{{ hidden_var }}",
        "{% endif %}",
    ])
    tmpl = Template.from_bytes(docx)
    assert "hidden_var" in tmpl.variables()


def test_required_variables_excludes_inside_if():
    """Variables only inside {% if %} blocks are not in required_variables."""
    docx = make_docx([
        "{{ always_needed }}",
        "{% if optional %}",
        "{{ conditional_var }}",
        "{% endif %}",
    ])
    tmpl = Template.from_bytes(docx)
    required = tmpl.required_variables()
    # always_needed is outside if block
    assert "always_needed" in required
    # conditional_var is inside if block, so not required
    assert "conditional_var" not in required


def test_required_variables_includes_outside_if():
    docx = make_docx([
        "{{ name }}",
        "Salary: {{ salary }}",
    ])
    tmpl = Template.from_bytes(docx)
    required = tmpl.required_variables()
    assert "name" in required
    assert "salary" in required


def test_variables_in_header_and_footer():
    """Variables in headers are discovered."""
    docx = make_docx_with_header("{{ body_var }}", "{{ header_var }}")
    tmpl = Template.from_bytes(docx)
    vars_ = tmpl.variables()
    assert "body_var" in vars_
    assert "header_var" in vars_


def test_variables_deduplicated():
    """Same variable used multiple times appears once."""
    docx = make_docx(["{{ name }}", "{{ name }}", "Hello {{ name }}"])
    tmpl = Template.from_bytes(docx)
    assert tmpl.variables().count("name") == 1


def test_variables_from_jinja2_expression():
    """{{ a if cond else b }} discovers multiple variables."""
    docx = make_docx(["{{ value if show else fallback }}"])
    tmpl = Template.from_bytes(docx)
    vars_ = tmpl.variables()
    assert "value" in vars_
    assert "show" in vars_
    assert "fallback" in vars_


def test_template_from_file(tmp_path):
    """Template.from_file() loads and renders correctly."""
    docx = make_docx(["{{ greeting }}"])
    path = tmp_path / "test.docx"
    path.write_bytes(docx)

    tmpl = Template.from_file(path)
    doc = tmpl.render({"greeting": "Hello!"})
    from tests.helpers.docx_builder import extract_text
    assert extract_text(doc.to_bytes()) == ["Hello!"]


def test_template_render_returns_document():
    """Template.render() returns a Document object."""
    from wordforge import Document

    docx = make_docx(["{{ x }}"])
    tmpl = Template.from_bytes(docx)
    doc = tmpl.render({"x": "test"})
    assert isinstance(doc, Document)


def test_no_variables():
    """Template with no tags has empty variables list."""
    docx = make_docx(["Plain text only."])
    tmpl = Template.from_bytes(docx)
    assert tmpl.variables() == []
    assert tmpl.required_variables() == []
