"""Port of upstream temml's ``src/functions/vcenter.js``, which centers its argument on the math axis."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function


def _handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="vcenter", mode=context.parser.mode, body=args[0])


def _mathml_builder(group: Any, style: Any) -> Any:
    """Use a math table to create vertically centered content."""
    mtd = mathml_tree.MathNode("mtd", [mml.build_group(group.body, style)])
    mtd.style["padding"] = "0"
    mtr = mathml_tree.MathNode("mtr", [mtd])
    return mathml_tree.MathNode("mtable", [mtr])


define_function(
    ["\\vcenter"],
    {"numArgs": 1, "argTypes": ["original"], "allowedInText": False},
    _handler,
    _mathml_builder,
    "vcenter",
)
