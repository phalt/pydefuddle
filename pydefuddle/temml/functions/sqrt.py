"""Port of upstream temml's ``src/functions/sqrt.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node, length
from pydefuddle.temml.define import define_function

# Letters that are x-height without a descender.
_X_HEIGHTS = [
    "a",
    "c",
    "e",
    "ı",
    "m",
    "n",
    "o",
    "r",
    "s",
    "u",
    "v",
    "w",
    "x",
    "z",
    "α",
    "ε",
    "ι",
    "κ",
    "ν",
    "ο",
    "π",
    "σ",
    "τ",
    "υ",
    "ω",
    "\\alpha",
    "\\epsilon",
    "\\iota",
    "\\kappa",
    "\\nu",
    "\\omega",
    "\\pi",
    "\\tau",
    "\\omega",
]


def _handler(context: Any, args: list, opt_args: list) -> Node:
    index = opt_args[0]
    body = args[0]
    # Chromium does not put enough space above an x-height letter, so insert a strut when the
    # body is entirely one such letter.
    if body.body and length(body.body) == 1 and body.body[0].text and body.body[0].text in _X_HEIGHTS:
        body.body.append(
            Node(
                type="rule",
                mode="math",
                shift=None,
                width=Node(number=0, unit="pt"),
                height=Node(number=0.5, unit="em"),
            )
        )
    return Node(type="sqrt", mode=context.parser.mode, body=body, index=index)


def _mathml_builder(group: Any, style: Any) -> Any:
    body, index = group.body, group.index
    if index:
        return mathml_tree.MathNode(
            "mroot", [mml.build_group(body, style), mml.build_group(index, style.increment_level())]
        )
    return mathml_tree.MathNode("msqrt", [mml.build_group(body, style)])


define_function(["\\sqrt"], {"numArgs": 1, "numOptionalArgs": 1}, _handler, _mathml_builder, "sqrt")
