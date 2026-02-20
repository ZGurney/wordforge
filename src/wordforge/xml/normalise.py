"""Pass 0: XML normalisation — clean up Word's messy XML before rendering."""

from lxml import etree

from .ns import (
    W_BODY,
    W_BOOKMARK_END,
    W_BOOKMARK_START,
    W_BR,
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
)


def normalise(root: etree._Element) -> None:
    """Apply all normalisation passes to an XML element (in-place).

    Passes applied in order:
      0a. Strip proofErr, reposition bookmarks, strip rPrChange
      0b. Flatten tracked changes (accept ins, reject del)
      0c. Unwrap content controls (sdt)
      0d. Normalise xml:space on <w:t> elements
    """
    _strip_rpr_change(root)
    _strip_prooferr(root)
    _reposition_bookmarks(root)
    _flatten_ins(root)
    _remove_del(root)
    _unwrap_sdts(root)
    _fix_whitespace(root)


# ── 0a helpers ───────────────────────────────────────────────────────────────

def _strip_rpr_change(root: etree._Element) -> None:
    """Remove <w:rPrChange> keeping the current (non-history) state."""
    for el in list(root.iter(W_RPR_CHANGE)):
        parent = el.getparent()
        if parent is not None:
            parent.remove(el)


def _strip_prooferr(root: etree._Element) -> None:
    """Remove all <w:proofErr> elements, preserving their tail text."""
    for el in list(root.iter(W_PROOFERR)):
        _remove_preserving_tail(el)


def _reposition_bookmarks(root: etree._Element) -> None:
    """Move <w:bookmarkStart/End> inside paragraphs to after the last run.

    This prevents bookmarks from splitting run sequences while still keeping
    them in the document for cross-reference purposes.
    """
    for para in list(root.iter(W_P)):
        bookmarks = [c for c in para if c.tag in (W_BOOKMARK_START, W_BOOKMARK_END)]
        if not bookmarks:
            continue

        children = list(para)
        run_indices = [i for i, c in enumerate(children) if c.tag == W_R]
        if not run_indices:
            continue  # No runs; leave bookmarks wherever they are

        last_run_idx = run_indices[-1]
        for bookmark in bookmarks:
            idx = list(para).index(bookmark)
            if idx <= last_run_idx:
                # Need to move this bookmark after the last run
                para.remove(bookmark)
                # Recompute last run index after removal
                children = list(para)
                run_indices = [i for i, c in enumerate(children) if c.tag == W_R]
                if run_indices:
                    last_run_idx = run_indices[-1]
                    para.insert(last_run_idx + 1, bookmark)
                else:
                    para.append(bookmark)


# ── 0b helpers ───────────────────────────────────────────────────────────────

def _flatten_ins(root: etree._Element) -> None:
    """Unwrap <w:ins> elements — accept all tracked insertions."""
    # Process iteratively until none remain (handles nested ins)
    while True:
        ins_list = list(root.iter(W_INS))
        if not ins_list:
            break
        for ins in ins_list:
            parent = ins.getparent()
            if parent is None:
                continue
            idx = list(parent).index(ins)
            children = list(ins)
            # Preserve tail text on the ins element
            if ins.tail:
                if children:
                    children[-1].tail = (children[-1].tail or "") + ins.tail
                elif idx > 0:
                    parent[idx - 1].tail = (parent[idx - 1].tail or "") + ins.tail
                else:
                    parent.text = (parent.text or "") + ins.tail
            for i, child in enumerate(children):
                parent.insert(idx + i, child)
            parent.remove(ins)
        # After processing this batch, check for any newly exposed ins
        if not list(root.iter(W_INS)):
            break


def _remove_del(root: etree._Element) -> None:
    """Remove <w:del> elements entirely — reject all tracked deletions."""
    for el in list(root.iter(W_DEL)):
        parent = el.getparent()
        if parent is not None:
            parent.remove(el)

    # Also remove any stray runs that contain <w:delText>
    for del_text in list(root.iter(W_DEL_TEXT)):
        run = del_text.getparent()
        if run is not None and run.tag == W_R:
            parent = run.getparent()
            if parent is not None:
                parent.remove(run)


# ── 0c helpers ───────────────────────────────────────────────────────────────

def _unwrap_sdts(root: etree._Element) -> None:
    """Unwrap all <w:sdt> content controls recursively until none remain."""
    while True:
        sdt_list = list(root.iter(W_SDT))
        if not sdt_list:
            break
        modified = False
        for sdt in sdt_list:
            parent = sdt.getparent()
            if parent is None:
                continue
            idx = list(parent).index(sdt)
            sdt_content = sdt.find(W_SDT_CONTENT)
            if sdt_content is None:
                # Empty SDT — just remove it
                if sdt.tail and idx > 0:
                    parent[idx - 1].tail = (parent[idx - 1].tail or "") + sdt.tail
                elif sdt.tail:
                    parent.text = (parent.text or "") + sdt.tail
                parent.remove(sdt)
                modified = True
                break  # Restart after tree modification
            children = list(sdt_content)
            if sdt.tail:
                if children:
                    children[-1].tail = (children[-1].tail or "") + sdt.tail
                elif idx > 0:
                    parent[idx - 1].tail = (parent[idx - 1].tail or "") + sdt.tail
                else:
                    parent.text = (parent.text or "") + sdt.tail
            for i, child in enumerate(children):
                parent.insert(idx + i, child)
            parent.remove(sdt)
            modified = True
            break  # Restart iteration after modifying tree
        if not modified:
            break


# ── 0d helpers ───────────────────────────────────────────────────────────────

def _fix_whitespace(root: etree._Element) -> None:
    """Set xml:space="preserve" on <w:t> elements with leading/trailing spaces."""
    for t in root.iter(W_T):
        text = t.text or ""
        if text and text != text.strip():
            t.set(XML_SPACE, "preserve")


# ── Utility ──────────────────────────────────────────────────────────────────

def _remove_preserving_tail(el: etree._Element) -> None:
    """Remove *el* from its parent, attaching its tail to the previous sibling or parent text."""
    parent = el.getparent()
    if parent is None:
        return
    children = list(parent)
    idx = children.index(el)
    if el.tail:
        if idx > 0:
            prev = children[idx - 1]
            prev.tail = (prev.tail or "") + el.tail
        else:
            parent.text = (parent.text or "") + el.tail
    parent.remove(el)
