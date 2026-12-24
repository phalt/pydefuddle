"""Port of upstream temml's ``src/functions/kern.js``, the horizontal spacing commands."""

from typing import Any

from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.parse_node import assert_node_type
from pydefuddle.temml.units import calculate_size
from pydefuddle.temml.utils import num_to_str


def space_character(width: float) -> str:
    if 0.05555 <= width <= 0.05556:
        return "\u200a"  # &VeryThinSpace;
    if 0.1666 <= width <= 0.1667:
        return "\u2009"  # &ThinSpace;
    if 0.2222 <= width <= 0.2223:
        return "\u2005"  # &MediumSpace;
    if 0.2777 <= width <= 0.2778:
        return "\u2005\u200a"  # &ThickSpace;
    return ""


def _handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    func_name = context.funcName
    size = assert_node_type(args[0], "size")
    if parser.settings.strict:
        math_function = func_name[1] == "m"  # \mkern, \mskip
        mu_unit = size.value.unit == "mu"
        if math_function:
            if not mu_unit:
                raise ParseError(
                    f"LaTeX's {func_name} supports only mu units, not {size.value.unit} units",
                    context.token,
                )
            if parser.mode != "math":
                raise ParseError(f"LaTeX's {func_name} works only in math mode", context.token)
        elif mu_unit:
            raise ParseError(f"LaTeX's {func_name} doesn't support mu units", context.token)
    return Node(type="kern", mode=parser.mode, dimension=size.value)


def _mathml_builder(group: Any, style: Any) -> Any:
    dimension = calculate_size(group.dimension, style)
    ch = space_character(dimension.number) if dimension.number > 0 and dimension.unit == "em" else ""
    if group.mode == "text" and len(ch) > 0:
        return mathml_tree.MathNode("mtext", [mathml_tree.TextNode(ch)])
    if dimension.number >= 0:
        node = mathml_tree.MathNode("mspace")
        node.set_attribute("width", num_to_str(dimension.number) + dimension.unit)
        return node
    # Not <mspace> or <mpadded>: WebKit recognizes a negative left margin only on an <mrow>.
    node = mathml_tree.MathNode("mrow")
    node.style["marginLeft"] = num_to_str(dimension.number) + dimension.unit
    return node


define_function(
    ["\\kern", "\\mkern", "\\hskip", "\\mskip"],
    {"numArgs": 1, "argTypes": ["size"], "primitive": True, "allowedInText": True},
    _handler,
    _mathml_builder,
    "kern",
)
