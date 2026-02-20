"""OOXML namespace constants and helper functions."""

# Core namespace URIs
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XML_NS = "http://www.w3.org/XML/1998/namespace"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
PKG_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

NSMAP = {
    "w": W,
    "r": R_NS,
    "xml": XML_NS,
    "mc": MC_NS,
}


def qn(tag: str, ns: str = W) -> str:
    """Return a Clark-notation qualified name: {namespace}localname."""
    return f"{{{ns}}}{tag}"


# ── Paragraph and run elements ──────────────────────────────────────────────
W_BODY = qn("body")
W_P = qn("p")
W_R = qn("r")
W_T = qn("t")
W_RPR = qn("rPr")
W_PPR = qn("pPr")
W_BR = qn("br")
W_TAB = qn("tab")
W_NO_BREAK_HYPHEN = qn("noBreakHyphen")
W_SECT_PR = qn("sectPr")

# ── Noise / formatting metadata ──────────────────────────────────────────────
W_PROOFERR = qn("proofErr")
W_BOOKMARK_START = qn("bookmarkStart")
W_BOOKMARK_END = qn("bookmarkEnd")
W_RPR_CHANGE = qn("rPrChange")

# ── Tracked changes ──────────────────────────────────────────────────────────
W_INS = qn("ins")
W_DEL = qn("del")
W_DEL_TEXT = qn("delText")

# ── Content controls ─────────────────────────────────────────────────────────
W_SDT = qn("sdt")
W_SDT_PR = qn("sdtPr")
W_SDT_END_PR = qn("sdtEndPr")
W_SDT_CONTENT = qn("sdtContent")

# ── Tables ───────────────────────────────────────────────────────────────────
W_TBL = qn("tbl")
W_TR = qn("tr")
W_TC = qn("tc")
W_TR_PR = qn("trPr")
W_TC_PR = qn("tcPr")

# ── Fields / hyperlinks / images ─────────────────────────────────────────────
W_HYPERLINK = qn("hyperlink")
W_FLD_CHAR = qn("fldChar")
W_INSTR_TEXT = qn("instrText")
W_FLD_SIMPLE = qn("fldSimple")
W_DRAWING = qn("drawing")

# ── xml:space attribute ──────────────────────────────────────────────────────
XML_SPACE = qn("space", XML_NS)
