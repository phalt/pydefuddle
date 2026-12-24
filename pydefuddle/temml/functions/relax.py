"""Port of upstream temml's ``src/functions/relax.js``."""

from typing import Any

from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function


def _handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="internal", mode=context.parser.mode)


define_function(
    ["\\relax"],
    {"numArgs": 0, "allowedInText": True, "allowedInArgument": True},
    _handler,
    None,
    "internal",
)
