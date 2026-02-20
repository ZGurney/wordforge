# wordforge

Pure-Python Jinja2 templating for Word (`.docx`) documents.

Write Jinja2 tags directly in a `.docx` template — variables, `{% if %}` blocks, and `{% for %}` loops — and wordforge renders them into a finished document, with no dependency on Microsoft Word, COM automation, or a UNO bridge.

## Features

- **Variable substitution** — `{{ variable_name }}`
- **Conditionals** — `{% if %} / {% elif %} / {% else %} / {% endif %}`
- **Loops** — `{% for item in items %}` … `{% endfor %}`
- **Table loops** — `{% for %}` tags in table rows clone the body rows per iteration
- **Headers & footers** — all processable XML parts are rendered
- **Built-in filters** — `date_format`, `currency`, `wordify`, `nl2br`
- **Template introspection** — discover required variables before rendering
- **PDF export** — via LibreOffice (optional)

## Requirements

- Python ≥ 3.11
- `lxml` ≥ 5.0
- `jinja2` ≥ 3.1
- LibreOffice on `PATH` (optional — only for PDF conversion)

## Installation

```bash
uv add wordforge
```

## Quick start

```python
import wordforge

result = wordforge.render("template.docx", {
    "name": "Alice",
    "role": "Senior Engineer",
})

with open("output.docx", "wb") as f:
    f.write(result)
```

## Templates

Create a `.docx` in Word (or any compatible editor) and type Jinja2 tags directly in the document body, headers, or footers.

### Variables

```
Dear {{ salutation }} {{ last_name }},
```

### Conditionals

Each `{% ... %}` tag must occupy its own paragraph.

```
{% if salary > 50000 %}
Your annual salary will be {{ salary | currency }}.
{% else %}
Your starting salary will be discussed at onboarding.
{% endif %}
```

### Loops

```
{% for item in items %}
{{ item.name }}: {{ item.description }}
{% endfor %}
```

Loops also work inside table rows: place `{% for %}` and `{% endfor %}` tags in dedicated rows and wordforge clones the rows between them for each iteration.

## Built-in filters

| Filter | Example | Output |
|--------|---------|--------|
| `date_format` | `{{ "2026-03-01" \| date_format }}` | `01 March 2026` |
| `currency` | `{{ 75000 \| currency }}` | `£75,000.00` |
| `wordify` | `{{ 42 \| wordify }}` | `forty-two` |
| `nl2br` | `{{ notes \| nl2br }}` | newlines preserved |

`date_format` accepts ISO (`YYYY-MM-DD`), `DD/MM/YYYY`, `MM/DD/YYYY`, or `DD-MM-YYYY` strings, as well as `datetime.date` / `datetime.datetime` objects. An optional format string can be passed: `{{ date \| date_format("%B %Y") }}`.

## Template class

```python
from wordforge import Template

t = Template.from_file("template.docx")

# All variables referenced anywhere in the template
print(t.variables())            # ['benefits', 'deadline', 'job_title', ...]

# Variables always required (not inside any {% if %} block)
print(t.required_variables())   # ['last_name', 'salutation', ...]

# Render and get a Document
doc = t.render(context)
doc.save("output.docx")
```

## Document class

```python
from wordforge import render, Document

doc = Document(render("template.docx", context))
doc.save("output.docx")

pdf_bytes = doc.to_pdf()   # requires LibreOffice
```

## PDF conversion

```python
import wordforge

docx_bytes = wordforge.render("template.docx", context)
pdf_bytes  = wordforge.to_pdf(docx_bytes)

with open("output.pdf", "wb") as f:
    f.write(pdf_bytes)
```

LibreOffice must be installed and on `PATH`. On macOS:

```bash
brew install --cask libreoffice
```

## Strict mode

By default, undefined variables render as an empty string. Pass `strict=True` to raise `MissingVariableError` instead:

```python
wordforge.render("template.docx", context, strict=True)
```

## Exceptions

| Exception | When raised |
|-----------|-------------|
| `WordforgeError` | Base class for all wordforge errors |
| `RenderError` | Jinja2 syntax or runtime error |
| `MissingVariableError` | Undefined variable in strict mode |
| `BlockError` | Unclosed or mismatched `{% %}` blocks |
| `PdfError` | LibreOffice conversion failure |

## Development

```bash
git clone https://github.com/ZGurney/wordforge.git
cd wordforge
uv sync --group dev
uv run pytest
```

Run only fast tests (skip LibreOffice-dependent ones):

```bash
uv run pytest -m "not slow"
```

## License

MIT — see [LICENSE](LICENSE).
