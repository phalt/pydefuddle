"""Port of upstream temml's ``src/functions/smash.js``: \\smash, with the AMS [tb] option."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function
from pydefuddle.temml.parse_node import assert_node_type


def _handler(context: Any, args: list, opt_args: list) -> Node:
    smash_height = False
    smash_depth = False
    tb_arg = opt_args[0] and assert_node_type(opt_args[0], "ordgroup")
    if tb_arg:
        # The optional [tb] argument is engaged.
        for node in tb_arg.body:
            letter = node.text
            if letter == "t":
                smash_height = True
            elif letter == "b":
                smash_depth = True
            else:
                smash_height = False
                smash_depth = False
                break
    else:
        smash_height = True
        smash_depth = True

    return Node(
        type="smash",
        mode=context.parser.mode,
        body=args[0],
        smashHeight=smash_height,
        smashDepth=smash_depth,
    )


def _mathml_builder(group: Any, style: Any) -> Any:
    node = mathml_tree.MathNode("mpadded", [mml.build_group(group.body, style)])

    if group.smashHeight:
        node.set_attribute("height", "0px")

    if group.smashDepth:
        node.set_attribute("depth", "0px")

    return node


define_function(
    ["\\smash"],
    {"numArgs": 1, "numOptionalArgs": 1, "allowedInText": True},
    _handler,
    _mathml_builder,
    "smash",
)
