"""Port of upstream temml's ``src/functions/symbolsOrd.js``.

The ``mathord`` and ``textord`` parse nodes come from the symbol table, through the parser.
"""

from typing import Any

from pydefuddle._js import js_re
from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_function_builders
from pydefuddle.temml.replace import variant_char
from pydefuddle.temml.utils import between, code_point_at
from pydefuddle.temml.variant import get_variant

_NUMBER_REGEX = js_re(r"/^\d(?:[\d,.]*\d)?$/")
_LATIN_REGEX = js_re(r"/[A-Ba-z]/")
_PRIMES = frozenset(["\\prime", "\\dprime", "\\trprime", "\\qprime", "\\backprime", "\\backdprime", "\\backtrprime"])


def _italic_number(text: Any, variant: str, tag: str) -> mathml_tree.MathNode:
    mn = mathml_tree.MathNode(tag, [text])
    wrapper = mathml_tree.MathNode("mstyle", [mn])
    wrapper.style["font-style"] = "italic"
    wrapper.style["font-family"] = "Cambria, 'Times New Roman', serif"
    if variant == "bold-italic":
        wrapper.style["font-weight"] = "bold"
    return wrapper


def _mathord_builder(group: Any, style: Any) -> Any:
    text = mml.make_text(group.text, group.mode, style)
    code_point = code_point_at(text.text)
    # Test for upper-case Greek
    default_variant = "normal" if between(code_point, 0x0390, 0x03AA) else "italic"
    variant = get_variant(group, style) or default_variant
    if variant == "script":
        text.text = variant_char(text.text, variant)
        return mathml_tree.MathNode("mi", [text], [style.font])
    elif variant != "italic":
        text.text = variant_char(text.text, variant)
    node = mathml_tree.MathNode("mi", [text])
    if variant == "normal":
        node.set_attribute("mathvariant", "normal")
        if len(text.text) == 1:
            # A Firefox bug applies spacing here, but there should be none. Fix it.
            mspace = mathml_tree.MathNode("mspace", [])
            node = mathml_tree.MathNode("mrow", [node, mspace])
    return node


define_function_builders("mathord", _mathord_builder)


def _textord_builder(group: Any, style: Any) -> Any:
    ch = group.text
    code_point = code_point_at(ch)
    if style.font_family == "textsc":
        # Convert small latin letters to small caps.
        if between(code_point, 96, 123):
            ch = TABLES.smallCaps[ch]
    text = mml.make_text(ch, group.mode, style)
    variant = get_variant(group, style) or "normal"

    if _NUMBER_REGEX.test(group.text):
        tag = "mtext" if group.mode == "text" else "mn"
        if variant in ("italic", "bold-italic"):
            return _italic_number(text, variant, tag)
        if variant != "normal":
            text.text = "".join(variant_char(c, variant) for c in text.text)
        node = mathml_tree.MathNode(tag, [text])
    elif group.mode == "text":
        if variant != "normal":
            text.text = variant_char(text.text, variant)
        node = mathml_tree.MathNode("mtext", [text])
    elif group.text in _PRIMES:
        node = mathml_tree.MathNode("mo", [text])
        node.classes.append("tml-prime")
    else:
        orig_text = text.text
        if variant != "italic":
            text.text = variant_char(text.text, variant)
        node = mathml_tree.MathNode("mi", [text])
        if text.text == orig_text and _LATIN_REGEX.test(orig_text):
            node.set_attribute("mathvariant", "italic")
    return node


define_function_builders("textord", _textord_builder)
