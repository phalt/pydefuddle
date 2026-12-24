"""Port of upstream temml's ``src/functions/rule.js``."""

from typing import Any

from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function
from pydefuddle.temml.parse_node import assert_node_type
from pydefuddle.temml.units import calculate_size
from pydefuddle.temml.utils import num_to_str


def _handler(context: Any, args: list, opt_args: list) -> Node:
    shift = opt_args[0]
    width = assert_node_type(args[0], "size")
    height = assert_node_type(args[1], "size")
    return Node(
        type="rule",
        mode=context.parser.mode,
        shift=shift and assert_node_type(shift, "size").value,
        width=width.value,
        height=height.value,
    )


def _mathml_builder(group: Any, style: Any) -> Any:
    width = calculate_size(group.width, style)
    height = calculate_size(group.height, style)
    shift = calculate_size(group.shift, style) if group.shift else Node(number=0, unit="em")
    color = (style.color and style.get_color()) or "black"

    rule = mathml_tree.MathNode("mspace")
    if width.number > 0 and height.number > 0:
        rule.set_attribute("mathbackground", color)
    rule.set_attribute("width", num_to_str(width.number) + width.unit)
    rule.set_attribute("height", num_to_str(height.number) + height.unit)
    if shift.number == 0:
        return rule

    wrapper = mathml_tree.MathNode("mpadded", [rule])
    if shift.number >= 0:
        wrapper.set_attribute("height", "+" + num_to_str(shift.number) + shift.unit)
    else:
        wrapper.set_attribute("height", num_to_str(shift.number) + shift.unit)
        wrapper.set_attribute("depth", "+" + num_to_str(-shift.number) + shift.unit)
    wrapper.set_attribute("voffset", num_to_str(shift.number) + shift.unit)
    return wrapper


define_function(
    ["\\rule"],
    {
        "numArgs": 2,
        "numOptionalArgs": 1,
        "allowedInText": True,
        "allowedInMath": True,
        "argTypes": ["size", "size", "size"],
    },
    _handler,
    _mathml_builder,
    "rule",
)
