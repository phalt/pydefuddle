"""Port of upstream temml's ``src/functions/char.js``.

``\\@char`` is internal: it turns a grouped decimal such as ``{123}`` into the symbol with that
code. The ``\\char`` macro expands to it.
"""

from typing import Any

from pydefuddle._js import parse_int
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.parse_node import assert_node_type
from pydefuddle.temml.utils import from_code_point


def _handler(context: Any, args: list, opt_args: list) -> Node:
    arg = assert_node_type(args[0], "ordgroup")
    number = ""
    for item in arg.body:
        number += assert_node_type(item, "textord").text
    code = parse_int(number)
    if code is None:
        raise ParseError(f"\\@char has non-numeric argument {number}", context.token)
    return Node(type="textord", mode=context.parser.mode, text=from_code_point(code))


define_function(["\\@char"], {"numArgs": 1, "allowedInText": True}, _handler, None, "textord")
