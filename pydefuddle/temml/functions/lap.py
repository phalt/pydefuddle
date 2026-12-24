"""Port of upstream temml's ``src/functions/lap.js``, the horizontal overlap functions."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node, length
from pydefuddle.temml.define import define_function, ordargument
from pydefuddle.temml.errors import ParseError

_TEXT_MODE_LAP = ["\\clap", "\\llap", "\\rlap"]


def _handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    func_name = context.funcName
    if func_name in _TEXT_MODE_LAP:
        if parser.settings.strict and parser.mode != "text":
            raise ParseError(
                f"{{{func_name}}} can be used only in text mode.\n Try \\math{func_name[1:]}",
                context.token,
            )
        func_name = func_name[1:]
    else:
        func_name = func_name[5:]
    return Node(type="lap", mode=parser.mode, alignment=func_name, body=args[0])


def _mathml_builder(group: Any, style: Any) -> Any:
    strut = None
    if group.alignment == "llap":
        # An invisible strut with the same depth as the group. The depth cannot be read, so use
        # the \vphantom method.
        phantom = mathml_tree.MathNode("mphantom", mml.build_expression(ordargument(group.body), style))
        strut = mathml_tree.MathNode("mpadded", [phantom])
        strut.set_attribute("width", "0.1px")  # Not 0: WebKit would hide it.

    inner = mml.build_group(group.body, style)
    if group.alignment == "llap":
        inner.style["position"] = "absolute"
        inner.style["right"] = "0"
        inner.style["bottom"] = "0"  # If the ink depth could be read, it would go here.
        node = mathml_tree.MathNode("mpadded", [strut, inner])
    else:
        node = mathml_tree.MathNode("mpadded", [inner])

    if group.alignment == "rlap":
        if length(group.body.body) > 0 and group.body.body[0].type == "genfrac":
            # In Firefox an <mpadded> squashes the 3/18em padding of a child \frac. Put it back.
            node.set_attribute("lspace", "0.16667em")
    else:
        offset = "-1" if group.alignment == "llap" else "-0.5"
        node.set_attribute("lspace", offset + "width")
        if group.alignment == "llap":
            node.style["position"] = "relative"
        else:
            node.style["display"] = "flex"
            node.style["justifyContent"] = "center"
    node.set_attribute("width", "0.1px")  # Not 0: WebKit would hide it.
    return node


define_function(
    ["\\mathllap", "\\mathrlap", "\\mathclap", "\\clap", "\\llap", "\\rlap"],
    {"numArgs": 1, "allowedInText": True},
    _handler,
    _mathml_builder,
    "lap",
)
