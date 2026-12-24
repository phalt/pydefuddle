"""Port of upstream temml's ``src/functions/multiscript.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.utils import js_truthy


def build_group(el: Any, style: Any, none_node: Any) -> Any:
    if not js_truthy(el):
        return none_node
    node = mml.build_group(el, style)
    if node.type == "mrow" and len(node.children) == 0:
        return none_node
    return node


def _handler(context: Any, args: list, opt_args: list) -> Any:
    parser = context.parser
    func_name = context.funcName
    if len(args[2].body) == 0:
        raise ParseError(func_name + "cannot parse an empty base.")
    base = args[2].body[0]
    if parser.settings.strict and func_name == "\\sideset" and not base.symbol:
        raise ParseError("The base of \\sideset must be a big operator. Try \\prescript.")

    if (len(args[0].body) > 0 and args[0].body[0].type != "supsub") or (
        len(args[1].body) > 0 and args[1].body[0].type != "supsub"
    ):
        raise ParseError(
            "\\sideset can parse only subscripts and superscripts in its first two arguments",
            context.token,
        )

    # The prescripts and postscripts come wrapped in a supsub.
    prescripts = args[0].body[0] if len(args[0].body) > 0 else None
    postscripts = args[1].body[0] if len(args[1].body) > 0 else None

    if not prescripts and not postscripts:
        return base
    if not prescripts:
        # It's not a multi-script. Get a \textstyle supsub.
        return Node(
            type="styling",
            mode=parser.mode,
            scriptLevel="text",
            body=[
                Node(
                    type="supsub",
                    mode=parser.mode,
                    base=base,
                    sup=postscripts.sup,
                    sub=postscripts.sub,
                )
            ],
        )
    return Node(
        type="multiscript",
        mode=parser.mode,
        isSideset=func_name == "\\sideset",
        prescripts=prescripts,
        postscripts=postscripts,
        base=base,
    )


def _mathml_builder(group: Any, style: Any) -> Any:
    base = mml.build_group(group.base, style)

    prescripts_node = mathml_tree.MathNode("mprescripts")
    none_node = mathml_tree.MathNode("none")

    pre_sub = build_group(group.prescripts.sub, style, none_node)
    pre_sup = build_group(group.prescripts.sup, style, none_node)
    if group.isSideset:
        # This seems silly, but LaTeX does it. Firefox ignores it.
        pre_sub.set_attribute("style", "text-align: left;")
        pre_sup.set_attribute("style", "text-align: left;")

    if group.postscripts:
        post_sub = build_group(group.postscripts.sub, style, none_node)
        post_sup = build_group(group.postscripts.sup, style, none_node)
        children = [base, post_sub, post_sup, prescripts_node, pre_sub, pre_sup]
    else:
        children = [base, prescripts_node, pre_sub, pre_sup]

    return mathml_tree.MathNode("mmultiscripts", children)


# See the macros table for \prescript.
define_function(["\\sideset", "\\pres@cript"], {"numArgs": 3}, _handler, _mathml_builder, "multiscript")
