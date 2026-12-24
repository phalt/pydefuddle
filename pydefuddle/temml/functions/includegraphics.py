"""Port of upstream temml's ``src/functions/includegraphics.js``."""

from typing import Any

from pydefuddle._js import js_re, trim
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node, prop
from pydefuddle.temml.define import define_function
from pydefuddle.temml.dom_tree import Img
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.parse_node import assert_node_type
from pydefuddle.temml.units import calculate_size, valid_unit
from pydefuddle.temml.utils import js_number, num_to_str

_PLAIN_NUMBER = js_re(r"/^[-+]? *(\d+(\.\d*)?|\.\d+)$/")
_SIZE = js_re(r"/([-+]?) *(\d+(?:\.\d*)?|\.\d+) *([a-z]{2})/")
_PATH = js_re(r"/^.*[\\\/]/")


def _size_data(text: str) -> Node:
    if _PLAIN_NUMBER.test(text):
        # A number with no unit. The default unit is bp, per the graphix package.
        return Node(number=js_number(text), unit="bp")
    match = _SIZE.match(text)
    if not match:
        raise ParseError("Invalid size: '" + text + "' in \\includegraphics")
    data = Node(number=js_number(match[1] + match[2]), unit=match[3])
    if not valid_unit(data):
        raise ParseError("Invalid unit: '" + data.unit + "' in \\includegraphics.")
    return data


def _handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    width = Node(number=0, unit="em")
    height = Node(number=0.9, unit="em")  # sorta character sized
    totalheight = Node(number=0, unit="em")
    alt = ""

    if opt_args[0]:
        attribute_str = assert_node_type(opt_args[0], "raw").string

        # The parser does not read key/value pairs; this is a plain string.
        for attribute in attribute_str.split(","):
            key_val = attribute.split("=")
            if len(key_val) == 2:
                text = trim(key_val[1])
                key = trim(key_val[0])
                if key == "alt":
                    alt = text
                elif key == "width":
                    width = _size_data(text)
                elif key == "height":
                    height = _size_data(text)
                elif key == "totalheight":
                    totalheight = _size_data(text)
                else:
                    raise ParseError("Invalid key: '" + key_val[0] + "' in \\includegraphics.")

    src = assert_node_type(args[0], "url").url

    if alt == "":
        # No alt given. Use the file name, with the path and extension stripped away.
        alt = _PATH.replace(src, "")
        alt = alt[: max(alt.rfind("."), 0)]

    if not parser.settings.is_trusted({"command": "\\includegraphics", "url": src}):
        raise ParseError('Function "\\includegraphics" is not trusted', context.token)

    return Node(
        type="includegraphics",
        mode=parser.mode,
        alt=alt,
        width=width,
        height=height,
        totalheight=totalheight,
        src=src,
    )


def _mathml_builder(group: Any, style: Any) -> Any:
    height = calculate_size(group.height, style)
    depth = Node(number=0, unit="em")

    if group.totalheight.number > 0 and (
        group.totalheight.unit == height.unit and group.totalheight.number > height.number
    ):
        depth.number = group.totalheight.number - height.number
        depth.unit = height.unit

    # Upstream leaves the width a plain zero when the group has none.
    width: Any = 0
    if group.width.number > 0:
        width = calculate_size(group.width, style)

    graphic_style = {"height": num_to_str(height.number + depth.number) + "em"}
    if (prop(width, "number") or 0) > 0:
        graphic_style["width"] = num_to_str(width.number) + width.unit
    if depth.number > 0:
        graphic_style["verticalAlign"] = num_to_str(-depth.number) + depth.unit

    node = Img(group.src, group.alt, graphic_style)
    node.height = height
    node.depth = depth
    return mathml_tree.MathNode("mtext", [node])


define_function(
    ["\\includegraphics"],
    {"numArgs": 1, "numOptionalArgs": 1, "argTypes": ["raw", "url"], "allowedInText": False},
    _handler,
    _mathml_builder,
    "includegraphics",
)
