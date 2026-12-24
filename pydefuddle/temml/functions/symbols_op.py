"""Port of upstream temml's ``src/functions/symbolsOp.js``.

The ``atom`` parse nodes come from the symbol table, through the parser.
"""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml.define import define_function_builders
from pydefuddle.temml.functions.arrow import padding
from pydefuddle.temml.utils import between, code_point_at

_SHORT = ["\\shortmid", "\\nshortmid", "\\shortparallel", "\\nshortparallel", "\\smallsetminus"]
_ARROWS = ["\\Rsh", "\\Lsh", "\\restriction"]


def _is_arrow(text: str) -> bool:
    if len(text) == 1:
        code_point = code_point_at(text)
        return between(code_point, 0x218F, 0x2200)
    return "arrow" in text or "harpoon" in text or text in _ARROWS


def _mathml_builder(group: Any, style: Any) -> Any:
    node = mathml_tree.MathNode("mo", [mml.make_text(group.text, group.mode)])
    if group.family == "punct":
        node.set_attribute("separator", "true")
    elif group.family in ("open", "close"):
        # Delimiters built here should not stretch vertically; see delimiter.py for those.
        if group.family == "open":
            node.set_attribute("form", "prefix")
            # Set an explicit attribute for stretch. Otherwise Firefox may do it wrong.
            node.set_attribute("stretchy", "false")
        elif group.family == "close":
            node.set_attribute("form", "postfix")
            node.set_attribute("stretchy", "false")
    elif group.text == "\\mid":
        # Firefox messes up this spacing at the end of an <mrow>, so set it explicitly.
        node.set_attribute("lspace", "0.22em")  # medium space
        node.set_attribute("rspace", "0.22em")
        node.set_attribute("stretchy", "false")
    elif group.family == "rel" and _is_arrow(group.text):
        node.set_attribute("stretchy", "false")
    elif group.text in _SHORT:
        node.set_attribute("mathsize", "70%")
    elif group.text == ":":
        # ":" is not in the MathML operator dictionary. Give it BIN spacing.
        node.attributes["lspace"] = "0.2222em"
        node.attributes["rspace"] = "0.2222em"
    elif group.needsSpacing:
        # Fix a MathML bug that occurs when a <mo> is between two <mtext> elements.
        if group.family == "bin":
            return mathml_tree.MathNode("mrow", [padding(0.222), node, padding(0.222)])
        return mathml_tree.MathNode("mrow", [padding(0.2778), node, padding(0.2778)])  # REL spacing
    return node


define_function_builders("atom", _mathml_builder)
