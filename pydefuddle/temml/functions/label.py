"""Port of upstream temml's ``src/functions/label.js``."""

from typing import Any

from pydefuddle._js import js_re
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function

# Limit valid characters to a small set, for safety.
INVALID_ID_REGEX = js_re(r"/[^A-Za-z_0-9-]/g")


def _handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="label", mode=context.parser.mode, string=INVALID_ID_REGEX.replace(args[0].string, ""))


def _mathml_builder(group: Any, style: Any) -> Any:
    """A no-width, no-ink element with an HTML id."""
    node = mathml_tree.MathNode("mrow", [], ["tml-label"])
    if len(group.string) > 0:
        node.set_label(group.string)
    return node


define_function(["\\label"], {"numArgs": 1, "argTypes": ["raw"]}, _handler, _mathml_builder, "label")
