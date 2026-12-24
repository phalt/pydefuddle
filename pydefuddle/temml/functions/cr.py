"""Port of upstream temml's ``src/functions/cr.js``.

Row breaks within tabular environments, and line breaks at top level.
"""

from typing import Any

from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function
from pydefuddle.temml.parse_node import assert_node_type
from pydefuddle.temml.units import calculate_size
from pydefuddle.temml.utils import num_to_str


def _handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    size = parser.parse_size_group(True) if parser.gullet.future().text == "[" else None
    return Node(
        type="cr",
        mode=parser.mode,
        newLine=not parser.settings.display_mode,
        size=size and assert_node_type(size, "size").value,
    )


def _mathml_builder(group: Any, style: Any) -> Any:
    """Called only at top level, not within a tabular or array environment.

    MathML 3.0 calls for a newline to occur in an <mo> or an <mspace>.
    """
    node = mathml_tree.MathNode("mo")
    if group.newLine:
        node.set_attribute("linebreak", "newline")
        if group.size:
            size = calculate_size(group.size, style)
            node.set_attribute("height", num_to_str(size.number) + size.unit)
    return node


define_function(
    ["\\\\"],
    {"numArgs": 0, "numOptionalArgs": 0, "allowedInText": True},
    _handler,
    _mathml_builder,
    "cr",
)
