"""Port of upstream temml's ``src/functions/math.js``, switching from text mode back to math mode."""

from typing import Any

from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function
from pydefuddle.temml.errors import ParseError


def _handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    outer_mode = parser.mode
    parser.switch_mode("math")
    close = "\\)" if context.funcName == "\\(" else "$"
    body = parser.parse_expression(False, close)
    parser.expect(close)
    parser.switch_mode(outer_mode)
    return Node(type="ordgroup", mode=parser.mode, body=body)


define_function(
    ["\\(", "$"],
    {"numArgs": 0, "allowedInText": True, "allowedInMath": False},
    _handler,
    None,
    "ordgroup",
)


def _mismatch_handler(context: Any, args: list, opt_args: list) -> Any:
    # Upstream passes the argument list where a token belongs, which carries no location.
    raise ParseError(f"Mismatched {context.funcName}", args)


# Check for extra closing math delimiters. The node type is never used.
define_function(
    ["\\)", "\\]"],
    {"numArgs": 0, "allowedInText": True, "allowedInMath": False},
    _mismatch_handler,
    None,
    "text",
)
