"""Port of upstream temml's ``src/functions/phantom.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function, ordargument


def _phantom_handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="phantom", mode=context.parser.mode, body=ordargument(args[0]))


def _phantom_builder(group: Any, style: Any) -> Any:
    return mathml_tree.MathNode("mphantom", mml.build_expression(group.body, style))


define_function(["\\phantom"], {"numArgs": 1, "allowedInText": True}, _phantom_handler, _phantom_builder, "phantom")


def _hphantom_handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="hphantom", mode=context.parser.mode, body=args[0])


def _hphantom_builder(group: Any, style: Any) -> Any:
    inner = mml.build_expression(ordargument(group.body), style)
    node = mathml_tree.MathNode("mpadded", [mathml_tree.MathNode("mphantom", inner)])
    node.set_attribute("height", "0px")
    node.set_attribute("depth", "0px")
    return node


define_function(
    ["\\hphantom"],
    {"numArgs": 1, "allowedInText": True},
    _hphantom_handler,
    _hphantom_builder,
    "hphantom",
)


def _vphantom_handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="vphantom", mode=context.parser.mode, body=args[0])


def _vphantom_builder(group: Any, style: Any) -> Any:
    inner = mml.build_expression(ordargument(group.body), style)
    node = mathml_tree.MathNode("mpadded", [mathml_tree.MathNode("mphantom", inner)])
    node.set_attribute("width", "0.1px")
    return node


define_function(
    ["\\vphantom"],
    {"numArgs": 1, "allowedInText": True},
    _vphantom_handler,
    _vphantom_builder,
    "vphantom",
)
