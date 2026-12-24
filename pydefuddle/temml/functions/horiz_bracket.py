"""Port of upstream temml's ``src/functions/horizBracket.js``, the horizontal stretchy brackets."""

from typing import Any

from pydefuddle._js import js_re
from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree, stretchy
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function

_OVER_REGEX = js_re(r"/^\\over/")


def _handler(context: Any, args: list, opt_args: list) -> Node:
    func_name = context.funcName
    return Node(
        type="horizBracket",
        mode=context.parser.mode,
        label=func_name,
        isOver=_OVER_REGEX.test(func_name),
        base=args[0],
    )


def _mathml_builder(group: Any, style: Any) -> Any:
    accent_node = stretchy.mathml_node(group.label)
    accent_node.style["math-depth"] = 0
    return mathml_tree.MathNode(
        "mover" if group.isOver else "munder", [mml.build_group(group.base, style), accent_node]
    )


define_function(
    ["\\overbrace", "\\underbrace", "\\overbracket", "\\underbracket"],
    {"numArgs": 1},
    _handler,
    _mathml_builder,
    "horizBracket",
)
