"""Port of upstream temml's ``src/stretchy.js``, which builds horizontal stretchy elements."""

from typing import Any

from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import prop
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.utils import between, code_point_at, js_truthy


def _estimated_width(node: Any) -> float:
    # A \verb body is a plain string, which then falls through to the last branch.
    width = 0.0
    body = prop(node, "body")
    if js_truthy(body) and isinstance(body, list):
        for item in body:
            width += _estimated_width(item)
    elif js_truthy(body):
        width += _estimated_width(body)
    elif prop(node, "type") == "supsub":
        width += _estimated_width(node.base)
        if node.sub:
            width += 0.7 * _estimated_width(node.sub)
        if node.sup:
            width += 0.7 * _estimated_width(node.sup)
    elif prop(node, "type") in ("mathord", "textord"):
        for ch in node.text:
            code_point = code_point_at(ch)
            if between(code_point, 0x60, 0x7B) or between(code_point, 0x03B0, 0x3CA):
                width += 0.56  # lower case latin or greek, the advance width of n
            elif between(code_point, 0x2F, 0x3A):
                width += 0.50  # numerals
            else:
                width += 0.92  # the advance width of M
    else:
        width += 1.0
    return width


def mathml_node(label: str) -> mathml_tree.MathNode:
    child = mathml_tree.TextNode(TABLES.stretchyCodePoint[label[1:]])
    node = mathml_tree.MathNode("mo", [child])
    node.set_attribute("stretchy", "true")
    return node


def accent_node(group: Any) -> mathml_tree.MathNode:
    mo = mathml_node(group.label)
    if "tilde" in group.label:
        width = _estimated_width(group.base)
        if 1 < width < 1.6:
            mo.classes.append("tml-tilde-2")
        elif 1.6 <= width < 2.5:
            mo.classes.append("tml-tilde-3")
        elif 2.5 <= width:
            mo.classes.append("tml-tilde-4")
    elif group.label in TABLES.wideHats:
        width = _estimated_width(group.base)
        if 0 < width <= 1:
            mo.classes.append("tml-hat-1")
        elif 1 < width < 1.6:
            mo.classes.append("tml-hat-2")
        elif 1.6 <= width < 2.5:
            mo.classes.append("tml-hat-3")
        elif 2.5 <= width:
            mo.classes.append("tml-hat-4")
    return mo
