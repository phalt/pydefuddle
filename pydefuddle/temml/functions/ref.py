"""Port of upstream temml's ``src/functions/ref.js``."""

from typing import Any

from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function
from pydefuddle.temml.dom_tree import AnchorNode
from pydefuddle.temml.functions.label import INVALID_ID_REGEX


def _handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(
        type="ref",
        mode=context.parser.mode,
        funcName=context.funcName,
        string=INVALID_ID_REGEX.replace(args[0].string, ""),
    )


def _mathml_builder(group: Any, style: Any) -> Any:
    """An empty ``<a>`` node; the post-processor fills in the target's tag or equation number."""
    classes = ["tml-ref"] if group.funcName == "\\ref" else ["tml-ref", "tml-eqref"]
    return AnchorNode("#" + group.string, classes, None)


define_function(["\\ref", "\\eqref"], {"numArgs": 1, "argTypes": ["raw"]}, _handler, _mathml_builder, "ref")
