"""Tests for Pass 0: XML normalisation."""

import io

import pytest
from lxml import etree

from wordforge.xml.normalise import normalise
from wordforge.xml.ns import (
    W,
    W_BOOKMARK_END,
    W_BOOKMARK_START,
    W_DEL,
    W_DEL_TEXT,
    W_INS,
    W_P,
    W_PROOFERR,
    W_R,
    W_RPR,
    W_RPR_CHANGE,
    W_SDT,
    W_SDT_CONTENT,
    W_T,
    XML_SPACE,
    qn,
)

# ── Helpers ───────────────────────────────────────────────────────────────────

def _parse(xml: str) -> etree._Element:
    """Parse an XML fragment and return the root element."""
    return etree.fromstring(xml.encode())


def _para_text(root: etree._Element) -> str:
    return "".join(t.text or "" for t in root.iter(W_T))


def _build_para(*run_texts: str) -> etree._Element:
    """Build a <w:p> with one run per text item."""
    para = etree.Element(W_P, nsmap={"w": W})
    for text in run_texts:
        r = etree.SubElement(para, W_R)
        t = etree.SubElement(r, W_T)
        t.text = text
    return para


# ── 0a: proofErr ──────────────────────────────────────────────────────────────

def test_prooferr_removed_between_runs():
    para = etree.Element(W_P, nsmap={"w": W})
    r1 = etree.SubElement(para, W_R)
    t1 = etree.SubElement(r1, W_T)
    t1.text = "{{"
    proof = etree.SubElement(para, W_PROOFERR)
    proof.set(qn("type"), "spellStart")
    r2 = etree.SubElement(para, W_R)
    t2 = etree.SubElement(r2, W_T)
    t2.text = "name}}"

    normalise(para)

    assert para.find(W_PROOFERR) is None
    assert _para_text(para) == "{{name}}"


def test_prooferr_removed_at_start_of_paragraph():
    para = etree.Element(W_P, nsmap={"w": W})
    proof = etree.SubElement(para, W_PROOFERR)
    proof.set(qn("type"), "spellStart")
    r = etree.SubElement(para, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "hello"

    normalise(para)

    assert para.find(W_PROOFERR) is None
    assert _para_text(para) == "hello"


# ── 0a: SDT ───────────────────────────────────────────────────────────────────

def test_sdt_simple_unwrapped():
    """SDT with direct runs in sdtContent is unwrapped."""
    para = etree.Element(W_P, nsmap={"w": W})
    sdt = etree.SubElement(para, W_SDT)
    sdt_pr = etree.SubElement(sdt, qn("sdtPr"))
    sdt_content = etree.SubElement(sdt, W_SDT_CONTENT)
    r = etree.SubElement(sdt_content, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "{{ name }}"

    normalise(para)

    assert para.find(W_SDT) is None
    assert _para_text(para) == "{{ name }}"


def test_sdt_with_nested_paragraph():
    """SDT containing a <w:p> is unwrapped into the body."""
    body = etree.Element(qn("body"), nsmap={"w": W})
    sdt = etree.SubElement(body, W_SDT)
    sdt_content = etree.SubElement(sdt, W_SDT_CONTENT)
    inner_para = etree.SubElement(sdt_content, W_P)
    r = etree.SubElement(inner_para, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "nested"

    normalise(body)

    assert body.find(W_SDT) is None
    # The inner <w:p> should now be a direct child of body
    paras = body.findall(W_P)
    assert len(paras) == 1
    assert _para_text(paras[0]) == "nested"


def test_sdt_nested_inside_sdt():
    """SDT inside SDT is fully unwrapped."""
    para = etree.Element(W_P, nsmap={"w": W})
    outer_sdt = etree.SubElement(para, W_SDT)
    outer_content = etree.SubElement(outer_sdt, W_SDT_CONTENT)
    inner_sdt = etree.SubElement(outer_content, W_SDT)
    inner_content = etree.SubElement(inner_sdt, W_SDT_CONTENT)
    r = etree.SubElement(inner_content, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "deep"

    normalise(para)

    assert para.find(W_SDT) is None
    assert _para_text(para) == "deep"


def test_sdt_with_multiple_children():
    """SDT with multiple runs is fully extracted."""
    para = etree.Element(W_P, nsmap={"w": W})
    sdt = etree.SubElement(para, W_SDT)
    sdt_content = etree.SubElement(sdt, W_SDT_CONTENT)
    for text in ["{{ ", "name", " }}"]:
        r = etree.SubElement(sdt_content, W_R)
        t_el = etree.SubElement(r, W_T)
        t_el.text = text

    normalise(para)

    assert para.find(W_SDT) is None
    assert _para_text(para) == "{{ name }}"


def test_empty_sdt_content():
    """SDT with empty sdtContent is cleanly removed."""
    para = etree.Element(W_P, nsmap={"w": W})
    sdt = etree.SubElement(para, W_SDT)
    etree.SubElement(sdt, W_SDT_CONTENT)  # empty

    normalise(para)

    assert para.find(W_SDT) is None


def test_sdt_at_body_level():
    """Body-level SDT (not inside paragraph) is unwrapped."""
    body = etree.Element(qn("body"), nsmap={"w": W})
    regular_para = etree.SubElement(body, W_P)
    r = etree.SubElement(regular_para, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "before"

    sdt = etree.SubElement(body, W_SDT)
    sdt_content = etree.SubElement(sdt, W_SDT_CONTENT)
    inner_para = etree.SubElement(sdt_content, W_P)
    r2 = etree.SubElement(inner_para, W_R)
    t2 = etree.SubElement(r2, W_T)
    t2.text = "inside"

    normalise(body)

    assert body.find(W_SDT) is None
    paras = body.findall(W_P)
    assert len(paras) == 2


# ── 0b: Tracked changes ───────────────────────────────────────────────────────

def test_tracked_ins_accepted():
    """<w:ins> is unwrapped — tracked insertions are accepted."""
    para = etree.Element(W_P, nsmap={"w": W})
    ins = etree.SubElement(para, W_INS)
    ins.set(qn("id"), "1")
    ins.set(qn("author"), "Author")
    ins.set(qn("date"), "2024-01-01T00:00:00Z")
    r = etree.SubElement(ins, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "inserted"

    normalise(para)

    assert para.find(W_INS) is None
    assert _para_text(para) == "inserted"
    # The run should now be a direct child of para
    assert para.find(W_R) is not None


def test_tracked_del_removed():
    """<w:del> is removed entirely — tracked deletions are rejected."""
    para = etree.Element(W_P, nsmap={"w": W})
    r = etree.SubElement(para, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "kept"
    del_el = etree.SubElement(para, W_DEL)
    del_el.set(qn("id"), "2")
    del_run = etree.SubElement(del_el, W_R)
    del_text = etree.SubElement(del_run, W_DEL_TEXT)
    del_text.text = "deleted"

    normalise(para)

    assert para.find(W_DEL) is None
    assert _para_text(para) == "kept"


def test_mixed_prooferr_and_sdt():
    """proofErr and SDT in the same paragraph are both handled."""
    para = etree.Element(W_P, nsmap={"w": W})
    r1 = etree.SubElement(para, W_R)
    t1 = etree.SubElement(r1, W_T)
    t1.text = "{{"

    proof = etree.SubElement(para, W_PROOFERR)
    proof.set(qn("type"), "spellStart")

    sdt = etree.SubElement(para, W_SDT)
    sdt_content = etree.SubElement(sdt, W_SDT_CONTENT)
    r2 = etree.SubElement(sdt_content, W_R)
    t2 = etree.SubElement(r2, W_T)
    t2.text = "name"

    r3 = etree.SubElement(para, W_R)
    t3 = etree.SubElement(r3, W_T)
    t3.text = "}}"

    normalise(para)

    assert para.find(W_PROOFERR) is None
    assert para.find(W_SDT) is None
    assert _para_text(para) == "{{name}}"


def test_bookmark_preserved_after_normalise():
    """Bookmarks are moved to after the last run, not deleted."""
    para = etree.Element(W_P, nsmap={"w": W})
    bk_start = etree.SubElement(para, W_BOOKMARK_START)
    bk_start.set(qn("id"), "1")
    bk_start.set(qn("name"), "myBookmark")
    r = etree.SubElement(para, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "text"
    bk_end = etree.SubElement(para, W_BOOKMARK_END)
    bk_end.set(qn("id"), "1")

    normalise(para)

    # Bookmarks should still be present
    assert para.find(W_BOOKMARK_START) is not None
    assert para.find(W_BOOKMARK_END) is not None
    # Runs should still have their text
    assert _para_text(para) == "text"


def test_whitespace_preserved():
    """<w:t> with leading/trailing whitespace gets xml:space='preserve'."""
    para = etree.Element(W_P, nsmap={"w": W})
    r = etree.SubElement(para, W_R)
    t = etree.SubElement(r, W_T)
    t.text = " hello "

    normalise(para)

    t_el = para.find(".//" + W_T)
    assert t_el is not None
    assert t_el.get(XML_SPACE) == "preserve"


def test_whitespace_no_preserve_needed():
    """<w:t> without surrounding whitespace does not get xml:space='preserve'."""
    para = etree.Element(W_P, nsmap={"w": W})
    r = etree.SubElement(para, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "hello"

    normalise(para)

    t_el = para.find(".//" + W_T)
    assert t_el.get(XML_SPACE) is None


def test_idempotent():
    """Running normalise twice produces the same result as running it once."""
    para = _build_para("{{ name }}")
    proof = etree.Element(W_PROOFERR)
    proof.set(qn("type"), "spellStart")
    para.insert(0, proof)

    normalise(para)
    xml_once = etree.tostring(para)

    normalise(para)
    xml_twice = etree.tostring(para)

    assert xml_once == xml_twice


def test_rpr_change_stripped():
    """<w:rPrChange> inside <w:rPr> is removed, current state kept."""
    para = etree.Element(W_P, nsmap={"w": W})
    r = etree.SubElement(para, W_R)
    rpr = etree.SubElement(r, W_RPR)
    bold = etree.SubElement(rpr, qn("b"))
    rpr_change = etree.SubElement(rpr, W_RPR_CHANGE)
    rpr_change.set(qn("id"), "1")
    rpr_change.set(qn("author"), "Author")
    old_rpr = etree.SubElement(rpr_change, qn("rPr"))
    t = etree.SubElement(r, W_T)
    t.text = "text"

    normalise(para)

    assert rpr.find(W_RPR_CHANGE) is None
    assert rpr.find(qn("b")) is not None


# ── Additional edge cases for coverage ────────────────────────────────────────

def test_bookmark_with_no_runs():
    """Paragraph with bookmarks but no runs: bookmarks left unchanged (line 73)."""
    para = etree.Element(W_P, nsmap={"w": W})
    bk_start = etree.SubElement(para, W_BOOKMARK_START)
    bk_start.set(qn("id"), "1")
    bk_start.set(qn("name"), "bk")
    # No <w:r> elements — _reposition_bookmarks should do nothing
    normalise(para)
    assert para.find(W_BOOKMARK_START) is not None


def test_ins_with_tail_has_children():
    """<w:ins> with children AND tail: tail appended to last child (lines 108-109)."""
    para = etree.Element(W_P, nsmap={"w": W})
    ins = etree.SubElement(para, W_INS)
    ins.set(qn("id"), "1")
    r = etree.SubElement(ins, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "inserted"
    ins.tail = " suffix"

    normalise(para)

    assert para.find(W_INS) is None
    assert _para_text(para) == "inserted"
    # The run (now promoted) should have the tail
    run = para.find(W_R)
    assert run is not None
    assert run.tail == " suffix"


def test_ins_with_tail_no_children_preceding_sibling():
    """<w:ins> with tail but no children: tail appended to preceding sibling (lines 110-111)."""
    para = etree.Element(W_P, nsmap={"w": W})
    r_before = etree.SubElement(para, W_R)
    t_before = etree.SubElement(r_before, W_T)
    t_before.text = "before"
    # Empty ins (no children) with tail, not first child
    ins = etree.SubElement(para, W_INS)
    ins.set(qn("id"), "1")
    ins.tail = " tail"

    normalise(para)

    assert para.find(W_INS) is None
    assert r_before.tail == " tail"


def test_ins_with_tail_first_child():
    """<w:ins> as first child with no children and a tail: tail to parent.text (lines 112-113)."""
    para = etree.Element(W_P, nsmap={"w": W})
    ins = etree.Element(W_INS)
    ins.set(qn("id"), "1")
    ins.tail = "prefix text"
    para.insert(0, ins)  # First and only child, no inner runs

    normalise(para)

    assert para.find(W_INS) is None
    assert "prefix text" in (para.text or "")


def test_stray_del_text_in_run():
    """A <w:r> with <w:delText> not inside <w:del> is removed (lines 131-135)."""
    para = etree.Element(W_P, nsmap={"w": W})
    r_normal = etree.SubElement(para, W_R)
    t_normal = etree.SubElement(r_normal, W_T)
    t_normal.text = "normal"
    # Stray run with delText outside of any <w:del>
    r_stray = etree.SubElement(para, W_R)
    del_text_el = etree.SubElement(r_stray, W_DEL_TEXT)
    del_text_el.text = "deleted"

    normalise(para)

    assert _para_text(para) == "normal"
    assert r_stray.getparent() is None  # Removed from tree


def test_sdt_without_sdt_content():
    """SDT with no sdtContent child at all is cleanly removed (lines 159-161)."""
    para = etree.Element(W_P, nsmap={"w": W})
    r_before = etree.SubElement(para, W_R)
    t_before = etree.SubElement(r_before, W_T)
    t_before.text = "before"
    # SDT with no sdtContent element at all (not even an empty one)
    sdt = etree.SubElement(para, W_SDT)
    r_after = etree.SubElement(para, W_R)
    t_after = etree.SubElement(r_after, W_T)
    t_after.text = "after"

    normalise(para)

    assert para.find(W_SDT) is None
    assert _para_text(para) == "beforeafter"


def test_sdt_without_sdt_content_with_tail_not_first():
    """SDT with no sdtContent, with tail, as non-first child (lines 155-156)."""
    para = etree.Element(W_P, nsmap={"w": W})
    r_before = etree.SubElement(para, W_R)
    t_before = etree.SubElement(r_before, W_T)
    t_before.text = "before"
    sdt = etree.SubElement(para, W_SDT)
    sdt.tail = " tail"

    normalise(para)

    assert para.find(W_SDT) is None
    assert r_before.tail == " tail"


def test_sdt_without_sdt_content_with_tail_first():
    """SDT with no sdtContent, with tail, as first child (lines 157-158)."""
    para = etree.Element(W_P, nsmap={"w": W})
    sdt = etree.Element(W_SDT)
    sdt.tail = "after text"
    para.insert(0, sdt)  # First child, no sdtContent

    normalise(para)

    assert para.find(W_SDT) is None
    assert "after text" in (para.text or "")


def test_sdt_with_tail_and_content_children():
    """SDT with tail and sdtContent with children: tail to last child (lines 164-165)."""
    para = etree.Element(W_P, nsmap={"w": W})
    r_before = etree.SubElement(para, W_R)
    t_before = etree.SubElement(r_before, W_T)
    t_before.text = "before"
    sdt = etree.SubElement(para, W_SDT)
    sdt_content = etree.SubElement(sdt, W_SDT_CONTENT)
    r = etree.SubElement(sdt_content, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "content"
    sdt.tail = " suffix"

    normalise(para)

    assert para.find(W_SDT) is None
    assert _para_text(para) == "beforecontent"
    # The promoted run should carry the sdt's tail
    runs = [c for c in para if c.tag == W_R]
    assert len(runs) == 2
    assert runs[1].tail == " suffix"


def test_sdt_with_tail_empty_content_not_first():
    """SDT with tail, empty sdtContent, as non-first child (lines 166-167)."""
    para = etree.Element(W_P, nsmap={"w": W})
    r_before = etree.SubElement(para, W_R)
    t_before = etree.SubElement(r_before, W_T)
    t_before.text = "before"
    sdt = etree.SubElement(para, W_SDT)
    etree.SubElement(sdt, W_SDT_CONTENT)  # empty sdtContent
    sdt.tail = " tail"

    normalise(para)

    assert para.find(W_SDT) is None
    assert r_before.tail == " tail"


def test_sdt_with_tail_empty_content_first():
    """SDT with tail, empty sdtContent, as first child (lines 168-169)."""
    para = etree.Element(W_P, nsmap={"w": W})
    sdt = etree.Element(W_SDT)
    etree.SubElement(sdt, W_SDT_CONTENT)  # empty sdtContent
    sdt.tail = "after text"
    para.insert(0, sdt)  # First child

    normalise(para)

    assert para.find(W_SDT) is None
    assert "after text" in (para.text or "")


def test_unwrap_sdts_root_is_sdt():
    """_unwrap_sdts with root being an orphan sdt exits cleanly (lines 150, 176)."""
    from wordforge.xml.normalise import _unwrap_sdts

    # Create an SDT with no parent — it will be iterated but skipped (line 150),
    # then 'modified' stays False causing the while loop to break (line 176).
    sdt = etree.Element(W_SDT)
    sdt_content = etree.SubElement(sdt, W_SDT_CONTENT)
    r = etree.SubElement(sdt_content, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "text"

    _unwrap_sdts(sdt)  # Should not raise or infinite-loop

    # The root sdt remains intact (no parent to insert content into)
    assert sdt.find(W_SDT_CONTENT) is not None


def test_remove_preserving_tail_no_parent():
    """_remove_preserving_tail with orphan element is a no-op (line 195)."""
    from wordforge.xml.normalise import _remove_preserving_tail

    orphan = etree.Element(W_PROOFERR)
    orphan.tail = "some tail"
    _remove_preserving_tail(orphan)  # Should not raise


def test_prooferr_with_tail_not_first_child():
    """proofErr with tail, not first child: tail preserved on preceding sibling (lines 199-201)."""
    para = etree.Element(W_P, nsmap={"w": W})
    r = etree.SubElement(para, W_R)
    t = etree.SubElement(r, W_T)
    t.text = "before"
    proof = etree.SubElement(para, W_PROOFERR)
    proof.set(qn("type"), "spellStart")
    proof.tail = " tail text"

    normalise(para)

    assert para.find(W_PROOFERR) is None
    run = para.find(W_R)
    assert run is not None
    assert run.tail == " tail text"


def test_prooferr_first_child_with_tail():
    """proofErr as first child with tail: tail goes to parent.text (lines 202-203)."""
    para = etree.Element(W_P, nsmap={"w": W})
    proof = etree.Element(W_PROOFERR)
    proof.set(qn("type"), "spellStart")
    proof.tail = "prefix text"
    para.insert(0, proof)  # First child

    normalise(para)

    assert para.find(W_PROOFERR) is None
    assert "prefix text" in (para.text or "")
