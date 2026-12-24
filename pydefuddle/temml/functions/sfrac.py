"""Port of upstream temml's ``src/functions/sfrac.js``."""

from typing import Any

from pydefuddle._js import js_re
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function
from pydefuddle.temml.errors import ParseError

_NUM_REGEX = js_re(r"/^[0-9]$/")
_NUM_SUBS = {
    "0": "₀",
    "1": "₁",
    "2": "₂",
    "3": "₃",
    "4": "₄",
    "5": "₅",
    "6": "₆",
    "7": "₇",
    "8": "₈",
    "9": "₉",
}
_NUM_SUPS = {
    "0": "⁰",
    "1": "¹",
    "2": "²",
    "3": "³",
    "4": "⁴",
    "5": "⁵",
    "6": "⁶",
    "7": "⁷",
    "8": "⁸",
    "9": "⁹",
}


def _handler(context: Any, args: list, opt_args: list) -> Node:
    numerator = ""
    for node in args[0].body:
        if node.type != "textord" or not _NUM_REGEX.test(node.text):
            raise ParseError("Numerator must be an integer.", node)
        numerator += node.text
    denominator = ""
    for node in args[1].body:
        if node.type != "textord" or not _NUM_REGEX.test(node.text):
            raise ParseError("Denominator must be an integer.", node)
        denominator += node.text
    return Node(type="sfrac", mode=context.parser.mode, numerator=numerator, denominator=denominator)


def _mathml_builder(group: Any, style: Any) -> Any:
    numerator = "".join(_NUM_SUPS[c] for c in group.numerator)
    denominator = "".join(_NUM_SUBS[c] for c in group.denominator)
    # Use a fraction slash.
    text = mathml_tree.TextNode(numerator + "\u2044" + denominator)
    return mathml_tree.MathNode("mn", [text], ["special-fraction"])


define_function(
    ["\\sfrac"],
    {"numArgs": 2, "allowedInText": True, "allowedInMath": True},
    _handler,
    _mathml_builder,
    "sfrac",
)
