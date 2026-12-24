"""Port of upstream temml's ``src/functions/raise.js``: \\raise, \\lower and \\raisebox."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_function
from pydefuddle.temml.parse_node import assert_node_type
from pydefuddle.temml.units import calculate_size
from pydefuddle.temml.utils import num_to_str


def _mathml_builder(group: Any, style: Any) -> Any:
    new_style = style.with_level(TABLES.StyleLevel["TEXT"])
    node = mathml_tree.MathNode("mpadded", [mml.build_group(group.body, new_style)])
    dy = calculate_size(group.dy, style)
    node.set_attribute("voffset", num_to_str(dy.number) + dy.unit)
    # The padding acts to increase the height in Chromium.
    if dy.number > 0:
        node.style["padding"] = num_to_str(dy.number) + dy.unit + " 0 0 0"
    else:
        node.style["padding"] = "0 0 " + num_to_str(abs(dy.number)) + dy.unit + " 0"
    return node


def _raise_handler(context: Any, args: list, opt_args: list) -> Node:
    amount = assert_node_type(args[0], "size").value
    if context.funcName == "\\lower":
        amount.number *= -1
    return Node(type="raise", mode=context.parser.mode, dy=amount, body=args[1])


define_function(
    ["\\raise", "\\lower"],
    {"numArgs": 2, "argTypes": ["size", "primitive"], "primitive": True},
    _raise_handler,
    _mathml_builder,
    "raise",
)


def _raisebox_handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(
        type="raise",
        mode=context.parser.mode,
        dy=assert_node_type(args[0], "size").value,
        body=args[1],
    )


define_function(
    ["\\raisebox"],
    {"numArgs": 2, "argTypes": ["size", "hbox"], "allowedInText": True},
    _raisebox_handler,
    _mathml_builder,
    "raise",
)
