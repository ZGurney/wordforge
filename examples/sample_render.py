"""
sample_render.py — End-to-end example of wordforge.

Creates a realistic contract-letter template programmatically, renders it
with a sample context, and prints the extracted paragraph text to verify output.

Run with:
    python examples/sample_render.py
"""

import io
import sys
import zipfile
from pathlib import Path

# Make sure we can import from the local src/ tree
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import wordforge
from lxml import etree

# ── Minimal .docx builder (no python-docx dependency) ────────────────────────

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XML_NS = "http://www.w3.org/XML/1998/namespace"

_NSMAP = {"w": W, "r": R_NS}

_CONTENT_TYPES = b"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml"
    ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>
"""

_RELS = b"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
    Target="word/document.xml"/>
</Relationships>
"""

_DOC_RELS = b"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
</Relationships>
"""


def _qn(tag: str, ns: str = W) -> str:
    return f"{{{ns}}}{tag}"


def _run(text: str, bold: bool = False) -> etree._Element:
    r = etree.Element(_qn("r"), nsmap=_NSMAP)
    if bold:
        rpr = etree.SubElement(r, _qn("rPr"))
        etree.SubElement(rpr, _qn("b"))
    t = etree.SubElement(r, _qn("t"))
    t.text = text
    if text != text.strip():
        t.set(f"{{{XML_NS}}}space", "preserve")
    return r


def _para(*parts: str | tuple) -> etree._Element:
    """Build a paragraph. Each part is either a plain str or (text, bold) tuple."""
    p = etree.Element(_qn("p"), nsmap=_NSMAP)
    for part in parts:
        if isinstance(part, tuple):
            p.append(_run(part[0], bold=part[1]))
        else:
            p.append(_run(part))
    return p


def _table_row(*cells: str) -> etree._Element:
    tr = etree.Element(_qn("tr"), nsmap=_NSMAP)
    for cell_text in cells:
        tc = etree.SubElement(tr, _qn("tc"))
        p = etree.SubElement(tc, _qn("p"))
        r = etree.SubElement(p, _qn("r"))
        t = etree.SubElement(r, _qn("t"))
        t.text = cell_text
    return tr


def build_template() -> bytes:
    """Build a realistic contract letter template as a .docx."""
    doc = etree.Element(_qn("document"), nsmap=_NSMAP)
    body = etree.SubElement(doc, _qn("body"))

    # ── Greeting ────────────────────────────────────────────────────────────
    body.append(_para("Dear ", ("{{ salutation }} {{ last_name }}", False), ","))

    # ── Opening paragraph ────────────────────────────────────────────────────
    body.append(_para(
        "We are pleased to offer you the position of ",
        ("{{ job_title }}", True),
        " at our company."
    ))

    # ── Conditional salary section ───────────────────────────────────────────
    body.append(_para("{% if salary > 50000 %}"))
    body.append(_para("Your annual salary will be ", ("{{ salary | currency }}", False), "."))
    body.append(_para("{% else %}"))
    body.append(_para("Your starting salary will be discussed during onboarding."))
    body.append(_para("{% endif %}"))

    # ── Start date ───────────────────────────────────────────────────────────
    body.append(_para("Your start date is: ", ("{{ start_date | date_format }}", False), "."))

    # ── Benefits table ───────────────────────────────────────────────────────
    body.append(_para("Your benefits package includes:"))

    tbl = etree.SubElement(body, _qn("tbl"))
    # Header row
    header_row = _table_row("Benefit", "Details")
    tbl.append(header_row)

    # Template for loop row
    for_row = _table_row("{% for benefit in benefits %}", "")
    tbl.append(for_row)
    body_row = _table_row("{{ benefit.name }}", "{{ benefit.description }}")
    tbl.append(body_row)
    endfor_row = _table_row("{% endfor %}", "")
    tbl.append(endfor_row)

    # ── Closing ──────────────────────────────────────────────────────────────
    body.append(_para(
        "Please sign and return this letter by ",
        ("{{ deadline | date_format }}", False),
        "."
    ))
    body.append(_para("Sincerely,"))
    body.append(_para(("{{ sender_name }}", True)))
    body.append(_para("{{ sender_title }}"))

    # sectPr (required)
    etree.SubElement(body, _qn("sectPr"))

    tree = etree.ElementTree(doc)
    buf = io.BytesIO()
    tree.write(buf, xml_declaration=True, encoding="UTF-8", standalone=True)
    doc_xml = buf.getvalue()

    # Pack into a ZIP
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _CONTENT_TYPES)
        zf.writestr("_rels/.rels", _RELS)
        zf.writestr("word/document.xml", doc_xml)
        zf.writestr("word/_rels/document.xml.rels", _DOC_RELS)
    return out.getvalue()


def extract_paragraphs(docx_bytes: bytes) -> list[str]:
    """Extract all paragraph texts from a rendered .docx."""
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zf:
        xml_bytes = zf.read("word/document.xml")
    root = etree.fromstring(xml_bytes)
    qp = _qn("p")
    qt = _qn("t")
    result = []
    for p in root.iter(qp):
        text = "".join(t.text or "" for t in p.iter(qt))
        result.append(text)
    return result


def main() -> None:
    print("=== wordforge sample render ===\n")

    # Build the template
    template_bytes = build_template()
    print(f"Template built: {len(template_bytes)} bytes")

    # Define context
    context = {
        "salutation": "Mr.",
        "last_name": "Smith",
        "job_title": "Senior Engineer",
        "salary": 75000,
        "start_date": "2026-03-01",
        "deadline": "2026-02-28",
        "sender_name": "Jane Doe",
        "sender_title": "Head of People",
        "benefits": [
            {"name": "Health Insurance", "description": "Full medical, dental & vision"},
            {"name": "Pension", "description": "5% employer contribution"},
            {"name": "Annual Leave", "description": "25 days per year"},
        ],
    }

    # Render
    rendered_bytes = wordforge.render(template_bytes, context)
    print(f"Rendered:  {len(rendered_bytes)} bytes\n")

    # Extract and display paragraphs
    paragraphs = extract_paragraphs(rendered_bytes)
    print("--- Rendered paragraphs ---")
    for i, para in enumerate(paragraphs):
        if para.strip():
            print(f"  [{i:02d}] {para}")

    # Verify key outputs
    all_text = " ".join(paragraphs)
    assert "Mr. Smith" in all_text, "Salutation not rendered"
    assert "Senior Engineer" in all_text, "Job title not rendered"
    assert "£75,000.00" in all_text, "Salary not rendered via currency filter"
    assert "01 March 2026" in all_text, "Start date not formatted correctly"
    assert "Health Insurance" in all_text, "Table loop benefit 1 not rendered"
    assert "Pension" in all_text, "Table loop benefit 2 not rendered"
    assert "Annual Leave" in all_text, "Table loop benefit 3 not rendered"
    assert "28 February 2026" in all_text, "Deadline not formatted correctly"
    assert "Jane Doe" in all_text, "Sender name not rendered"
    # Salary > 50000 branch should be included; else branch excluded
    assert "£75,000.00" in all_text
    assert "starting salary will be discussed" not in all_text, "Wrong conditional branch taken"

    print("\n✓ All assertions passed — sample render successful!")

    # Optionally save
    out_path = Path(__file__).parent / "sample_output.docx"
    out_path.write_bytes(rendered_bytes)
    print(f"✓ Output saved to {out_path}")


if __name__ == "__main__":
    main()
