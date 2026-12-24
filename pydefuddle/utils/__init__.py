"""Port of upstream ``src/utils.ts``."""

import re

from pydefuddle._js import js_re, trim, utf16
from pydefuddle.dom import SVG_NS, Element, Node

# CJK character ranges for use in regex character classes (BMP only).
CJK_CHAR_RANGES = r"\u3040-\u309f\u30a0-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7af"


def is_svg_element(el: Element) -> bool:
    return el.namespace_uri == SVG_NS or el.closest("svg") is not None


def trimmed_text(node: Node) -> str:
    return trim(node.text_content)


def text_preview(el: Node) -> str:
    units = utf16(trimmed_text(el))[:200]
    return units.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


_SPACES = js_re(r"/\s+/g")


def normalize_text(text: str) -> str:
    """Canonicalize quotes, dashes, whitespace and case, to compare titles and headings."""
    text = text.replace("\u00a0", " ")
    text = re.sub("[\u2018\u2019\u201a\u201b]", "'", text)
    text = re.sub("[\u2012\u2013\u2014\u2015]", "-", text)
    text = re.sub("[\u201c\u201d\u201e\u201f]", '"', text)
    text = text.replace("\u2026", "...")
    return trim(_SPACES.replace(text, " ")).lower()


_CJK = re.compile(f"[{CJK_CHAR_RANGES}]")
_WORD = re.compile(r"[^\x00-\x20]+")


def count_words(text: str) -> int:
    """Count words. Each CJK character counts as one word, and splits the words around it."""
    spaced, cjk_count = _CJK.subn(" ", text)
    return cjk_count + len(_WORD.findall(spaced))
