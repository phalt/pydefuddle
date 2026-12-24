"""Port of upstream temml's ``src/functions/sizing.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function
from pydefuddle.temml.mathml_tree import wrap_with_mstyle
from pydefuddle.temml.utils import to_fixed

# The size mappings are taken from TeX with \normalsize=10pt. MathML tracks the script level.
_SIZE_MAP = {
    "\\tiny": 0.5,
    "\\sixptsize": 0.6,
    "\\Tiny": 0.6,
    "\\scriptsize": 0.7,
    "\\footnotesize": 0.8,
    "\\small": 0.9,
    "\\normalsize": 1.0,
    "\\large": 1.2,
    "\\Large": 1.44,
    "\\LARGE": 1.728,
    "\\huge": 2.074,
    "\\Huge": 2.488,
}


def _handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    body = parser.parse_expression(False, context.breakOnTokenText, True)
    return Node(type="sizing", mode=parser.mode, funcName=context.funcName, body=body)


def _mathml_builder(group: Any, style: Any) -> Any:
    new_style = style.with_font_size(_SIZE_MAP[group.funcName])
    inner = mml.build_expression(group.body, new_style)
    node = wrap_with_mstyle(inner)
    factor = to_fixed(_SIZE_MAP[group.funcName] / style.font_size, 4)
    node.set_attribute("mathsize", factor + "em")
    return node


define_function(
    [
        "\\tiny",
        "\\sixptsize",
        "\\Tiny",
        "\\scriptsize",
        "\\footnotesize",
        "\\small",
        "\\normalsize",
        "\\large",
        "\\Large",
        "\\LARGE",
        "\\huge",
        "\\Huge",
    ],
    {"numArgs": 0, "allowedInText": True},
    _handler,
    _mathml_builder,
    "sizing",
)
