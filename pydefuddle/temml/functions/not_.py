"""Port of upstream temml's ``src/functions/not.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function, ordargument
from pydefuddle.temml.symbols import symbols
from pydefuddle.temml.utils import is_character_box


def _handler(context: Any, args: list, opt_args: list) -> Node:
    char_box = is_character_box(args[0])
    if char_box:
        body = ordargument(args[0])
        if body[0].text[0:1] == "\\":
            body[0].text = symbols()["math"][body[0].text]["replace"]
        # \u0338 is the Unicode Combining Long Solidus Overlay
        body[0].text = body[0].text[0:1] + "\u0338" + body[0].text[1:]
    else:
        # When the argument is not a character box, TeX does an awkward, poorly placed overlay,
        # and so does this.
        not_node = Node(type="textord", mode="math", text="\u0338")
        kern_node = Node(type="kern", mode="math", dimension=Node(number=-0.6, unit="em"))
        body = [not_node, kern_node, args[0]]
    return Node(type="not", mode=context.parser.mode, body=body, isCharacterBox=char_box)


def _mathml_builder(group: Any, style: Any) -> Any:
    if group.isCharacterBox:
        return mml.build_expression(group.body, style, True)[0]
    return mml.build_expression_row(group.body, style)


define_function(
    ["\\not"],
    {"numArgs": 1, "primitive": True, "allowedInText": False},
    _handler,
    _mathml_builder,
    "not",
)
