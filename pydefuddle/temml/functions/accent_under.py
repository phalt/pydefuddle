"""Port of upstream temml's ``src/functions/accentunder.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree, stretchy
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function


def _handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="accentUnder", mode=context.parser.mode, label=context.funcName, base=args[0])


def _mathml_builder(group: Any, style: Any) -> Any:
    accent_node = stretchy.accent_node(group)
    accent_node.style["math-depth"] = 0
    return mathml_tree.MathNode("munder", [mml.build_group(group.base, style), accent_node])


define_function(
    [
        "\\underleftarrow",
        "\\underrightarrow",
        "\\underleftrightarrow",
        "\\undergroup",
        "\\underparen",
        "\\utilde",
    ],
    {"numArgs": 1},
    _handler,
    _mathml_builder,
    "accentUnder",
)
