"""Shared pytest fixtures."""

import pytest

from tests.helpers.docx_builder import make_docx, make_table_docx


@pytest.fixture
def simple_template():
    """A .docx with a single {{ name }} variable."""
    return make_docx(["Hello {{ name }}!"])


@pytest.fixture
def multi_var_template():
    """A .docx with multiple variables."""
    return make_docx([
        "Dear {{ first }} {{ last }},",
        "Your salary is {{ salary }}.",
    ])


@pytest.fixture
def for_loop_template():
    """A .docx with a paragraph-level for loop."""
    return make_docx([
        "Items:",
        "{% for item in items %}",
        "- {{ item }}",
        "{% endfor %}",
        "End.",
    ])


@pytest.fixture
def table_loop_template():
    """A .docx with a table-row for loop."""
    return make_table_docx([
        ["{% for row in rows %}"],
        ["{{ row.name }}", "{{ row.value }}"],
        ["{% endfor %}"],
    ])
