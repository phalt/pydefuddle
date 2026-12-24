"""Port of upstream temml's ``src/functions/reflect.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function


def _handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="reflect", mode=context.parser.mode, body=args[0])


def _mathml_builder(group: Any, style: Any) -> Any:
    node = mml.build_group(group.body, style)
    node.style["transform"] = "scaleX(-1)"
    return node


define_function(
    ["\\reflectbox"],
    {"numArgs": 1, "argTypes": ["hbox"], "allowedInText": True},
    _handler,
    _mathml_builder,
    "reflect",
)
