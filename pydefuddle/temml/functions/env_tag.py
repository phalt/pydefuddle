"""Port of upstream temml's ``src/functions/envTag.js``."""

from typing import Any

from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function


def _tag_handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="envTag", mode=context.parser.mode, body=args[0])


def _mrow_builder(group: Any, style: Any) -> Any:
    return mathml_tree.MathNode("mrow")


define_function(["\\env@tag"], {"numArgs": 1, "argTypes": ["math"]}, _tag_handler, _mrow_builder, "envTag")


def _no_tag_handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="noTag", mode=context.parser.mode)


define_function(["\\env@notag"], {"numArgs": 0}, _no_tag_handler, _mrow_builder, "noTag")
