"""Programmatic minimal .docx construction for tests.

No dependency on python-docx — everything is built from raw ZIP + OOXML.
"""

from __future__ import annotations

import io
import zipfile
from typing import Union

from lxml import etree

# ── Namespace constants (local copy to avoid circular imports) ───────────────
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XML_NS = "http://www.w3.org/XML/1998/namespace"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"


def qn(tag: str, ns: str = W) -> str:
    return f"{{{ns}}}{tag}"


# ── Content-type / relationship XML strings ──────────────────────────────────

_CONTENT_TYPES = """\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml"
    ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>
"""

_RELS = """\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
    Target="word/document.xml"/>
</Relationships>
"""

_DOC_RELS = """\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
</Relationships>
"""

_DOC_NSMAP = {
    "w": W,
    "r": R_NS,
    "wpc": "http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
}


# ── Element builders ─────────────────────────────────────────────────────────

def _make_run(text: str, rpr_attrs: dict | None = None) -> etree._Element:
    """Build a <w:r> element."""
    run = etree.Element(qn("r"), nsmap=_DOC_NSMAP)
    if rpr_attrs:
        rpr = etree.SubElement(run, qn("rPr"))
        for attr_tag, attr_val in rpr_attrs.items():
            child = etree.SubElement(rpr, qn(attr_tag))
            if isinstance(attr_val, dict):
                for k, v in attr_val.items():
                    child.set(qn(k), v)
    t = etree.SubElement(run, qn("t"))
    t.text = text
    if text and text != text.strip():
        t.set(f"{{{XML_NS}}}space", "preserve")
    return run


def _make_para(
    content: Union[str, list[tuple[str, dict]]],
    ppr_attrs: dict | None = None,
) -> etree._Element:
    """Build a <w:p> element.

    *content* is either:
    - a plain string → single run with no formatting
    - list of (text, rPr_attrs) tuples → multiple runs
    """
    para = etree.Element(qn("p"), nsmap=_DOC_NSMAP)
    if ppr_attrs:
        ppr = etree.SubElement(para, qn("pPr"))
        # Simple pPr: just store as attributes for now

    if isinstance(content, str):
        para.append(_make_run(content))
    else:
        for text, rpr_attrs in content:
            para.append(_make_run(text, rpr_attrs))

    return para


def _make_document_xml(body_elements: list[etree._Element]) -> bytes:
    """Serialise a <w:document> tree to bytes."""
    doc = etree.Element(qn("document"), nsmap=_DOC_NSMAP)
    body = etree.SubElement(doc, qn("body"))
    for elem in body_elements:
        body.append(elem)
    sect_pr = etree.SubElement(body, qn("sectPr"))
    tree = etree.ElementTree(doc)
    buf = io.BytesIO()
    tree.write(buf, xml_declaration=True, encoding="UTF-8", standalone=True)
    return buf.getvalue()


def _pack_docx(document_xml: bytes, extra_parts: dict[str, bytes] | None = None) -> bytes:
    """Wrap *document_xml* in a minimal .docx ZIP."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _CONTENT_TYPES.encode())
        zf.writestr("_rels/.rels", _RELS.encode())
        zf.writestr("word/document.xml", document_xml)
        zf.writestr("word/_rels/document.xml.rels", _DOC_RELS.encode())
        if extra_parts:
            for name, data in extra_parts.items():
                zf.writestr(name, data)
    return buf.getvalue()


# ── Public helpers ────────────────────────────────────────────────────────────

def make_docx(paragraphs: list[Union[str, list[tuple[str, dict]]]]) -> bytes:
    """Build a minimal valid .docx with the given paragraphs.

    Args:
        paragraphs: list of either:
            - str: a single plain-text paragraph
            - list of (text, rPr_attrs): multi-run paragraph with formatting

    Returns:
        .docx bytes
    """
    elements = [_make_para(p) for p in paragraphs]
    doc_xml = _make_document_xml(elements)
    return _pack_docx(doc_xml)


def make_table_docx(rows: list[list[str]]) -> bytes:
    """Build a .docx with a single table. Each cell is a plain string."""
    tbl = etree.Element(qn("tbl"), nsmap=_DOC_NSMAP)
    for row_cells in rows:
        tr = etree.SubElement(tbl, qn("tr"))
        for cell_text in row_cells:
            tc = etree.SubElement(tr, qn("tc"))
            tc.append(_make_para(cell_text))
    doc_xml = _make_document_xml([tbl])
    return _pack_docx(doc_xml)


def make_docx_with_sdt(inner_text: str) -> bytes:
    """Build a .docx where the text is wrapped in a <w:sdt> content control."""
    para = etree.Element(qn("p"), nsmap=_DOC_NSMAP)
    sdt = etree.SubElement(para, qn("sdt"))
    sdt_pr = etree.SubElement(sdt, qn("sdtPr"))
    sdt_content = etree.SubElement(sdt, qn("sdtContent"))
    run = _make_run(inner_text)
    sdt_content.append(run)
    doc_xml = _make_document_xml([para])
    return _pack_docx(doc_xml)


def make_docx_with_prooferr(parts: list[str]) -> bytes:
    """Build a .docx where the paragraph has proofErr elements between runs."""
    para = etree.Element(qn("p"), nsmap=_DOC_NSMAP)
    for i, part in enumerate(parts):
        if i > 0:
            prooferr = etree.SubElement(para, qn("proofErr"))
            prooferr.set(qn("type"), "spellStart")
        para.append(_make_run(part))
    doc_xml = _make_document_xml([para])
    return _pack_docx(doc_xml)


def make_docx_with_tracked_changes(
    ins_text: str,
    del_text: str,
    normal_text: str,
) -> bytes:
    """Build a .docx with <w:ins> and <w:del> elements."""
    para = etree.Element(qn("p"), nsmap=_DOC_NSMAP)

    ins = etree.SubElement(para, qn("ins"))
    ins.set(qn("id"), "1")
    ins.set(qn("author"), "Test")
    ins.set(qn("date"), "2024-01-01T00:00:00Z")
    ins.append(_make_run(ins_text))

    del_el = etree.SubElement(para, qn("del"))
    del_el.set(qn("id"), "2")
    del_el.set(qn("author"), "Test")
    del_el.set(qn("date"), "2024-01-01T00:00:00Z")
    del_run = etree.SubElement(del_el, qn("r"))
    del_text_el = etree.SubElement(del_run, qn("delText"))
    del_text_el.text = del_text

    para.append(_make_run(normal_text))
    doc_xml = _make_document_xml([para])
    return _pack_docx(doc_xml)


def make_docx_with_header(body_text: str, header_text: str) -> bytes:
    """Build a .docx with a header containing template tags."""
    # Header XML
    hdr_doc = etree.Element(
        qn("hdr"),
        nsmap=_DOC_NSMAP,
    )
    hdr_para = _make_para(header_text)
    hdr_doc.append(hdr_para)
    hdr_buf = io.BytesIO()
    etree.ElementTree(hdr_doc).write(
        hdr_buf, xml_declaration=True, encoding="UTF-8", standalone=True
    )
    hdr_bytes = hdr_buf.getvalue()

    # Document body references the header via a relationship
    body_para = _make_para(body_text)
    doc_xml = _make_document_xml([body_para])

    # Add content type for header
    ct = _CONTENT_TYPES.replace(
        "</Types>",
        '  <Override PartName="/word/header1.xml"\n'
        '    ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>\n'
        "</Types>",
    )

    extra = {
        "word/header1.xml": hdr_bytes,
        # Override content types and rels
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ct.encode())
        zf.writestr("_rels/.rels", _RELS.encode())
        zf.writestr("word/document.xml", doc_xml)
        zf.writestr("word/_rels/document.xml.rels", _DOC_RELS.encode())
        zf.writestr("word/header1.xml", hdr_bytes)
    return buf.getvalue()


def extract_text(docx_bytes: bytes) -> list[str]:
    """Extract all paragraph texts from a .docx (for assertions)."""
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zf:
        xml_bytes = zf.read("word/document.xml")
    root = etree.fromstring(xml_bytes)
    texts = []
    for para in root.iter(qn("p")):
        text = "".join(t.text or "" for t in para.iter(qn("t")))
        texts.append(text)
    return texts


def extract_table_text(docx_bytes: bytes) -> list[list[str]]:
    """Extract all table cell texts from a .docx."""
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zf:
        xml_bytes = zf.read("word/document.xml")
    root = etree.fromstring(xml_bytes)
    result = []
    for tr in root.iter(qn("tr")):
        row = []
        for tc in tr.findall(qn("tc")):
            cell_text = "".join(t.text or "" for t in tc.iter(qn("t")))
            row.append(cell_text)
        result.append(row)
    return result
