"""Renderer: orchestrates all pipeline passes for a .docx template."""

from __future__ import annotations

import io
import zipfile
from typing import TYPE_CHECKING

from lxml import etree

from .xml.blocks import process_elements
from .xml.normalise import normalise
from .xml.ns import W_BODY, W_P, W_SECT_PR

if TYPE_CHECKING:
    from jinja2 import Environment


class Renderer:
    """Applies the wordforge processing pipeline to .docx bytes."""

    def __init__(self, env: "Environment") -> None:
        self._env = env

    def render(self, docx_bytes: bytes, context: dict) -> bytes:
        """Render all XML parts in *docx_bytes* with *context*.

        Returns the rendered .docx as bytes.
        """
        buf = io.BytesIO(docx_bytes)
        with zipfile.ZipFile(buf) as zin:
            names = zin.namelist()
            parts_raw: dict[str, bytes] = {name: zin.read(name) for name in names}

        parts_out: dict[str, bytes] = {}
        for name in names:
            if self._should_process(name):
                parts_out[name] = self._process_part(parts_raw[name], context)
            else:
                parts_out[name] = parts_raw[name]

        # Rebuild ZIP
        out_buf = io.BytesIO()
        with zipfile.ZipFile(out_buf, "w", zipfile.ZIP_DEFLATED) as zout:
            for name in names:
                zout.writestr(name, parts_out[name])
        return out_buf.getvalue()

    @staticmethod
    def _should_process(name: str) -> bool:
        """Return True for XML parts that contain user-visible text."""
        if name == "word/document.xml":
            return True
        if name.startswith("word/") and name.endswith(".xml"):
            basename = name[len("word/"):]
            if basename.startswith("header") or basename.startswith("footer"):
                return True
        return False

    def _process_part(self, xml_bytes: bytes, context: dict) -> bytes:
        """Apply all passes to a single XML part."""
        # Parse preserving namespace declarations as much as possible
        tree = etree.parse(io.BytesIO(xml_bytes))
        root = tree.getroot()

        # Pass 0: Normalise
        normalise(root)

        # Pass 1 + 2: Block processing and inline rendering (combined)
        self._process_body(root, context)

        # Pass 3: Serialise
        out = io.BytesIO()
        tree.write(out, xml_declaration=True, encoding="UTF-8", standalone=True)
        return out.getvalue()

    def _process_body(self, root: etree._Element, context: dict) -> None:
        """Apply block + inline processing to all body-like containers in *root*."""
        body = root.find(".//" + W_BODY)
        if body is not None:
            self._process_container(body, context)
        else:
            # Header/footer: the root may itself contain paragraphs directly
            self._process_container(root, context)

    def _process_container(self, container: etree._Element, context: dict) -> None:
        """Replace *container*'s children with fully-processed versions."""
        # Separate sectPr (must remain last in body)
        children = list(container)
        sect_pr = None
        elements: list[etree._Element] = []
        for child in children:
            if child.tag == W_SECT_PR:
                sect_pr = child
            else:
                elements.append(child)
            container.remove(child)

        processed = process_elements(elements, context, self._env)

        for elem in processed:
            container.append(elem)
        if sect_pr is not None:
            container.append(sect_pr)
