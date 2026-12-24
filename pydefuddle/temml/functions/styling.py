"""Port of upstream temml's ``src/functions/styling.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function
from pydefuddle.temml.mathml_tree import wrap_with_mstyle

_STYLE_MAP = {"display": 0, "text": 1, "script": 2, "scriptscript": 3}

_STYLE_ATTRIBUTES = {
    "display": ["0", "true"],
    "text": ["0", "false"],
    "script": ["1", "false"],
    "scriptscript": ["2", "false"],
}


def _handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    # parse out the implicit body
    body = parser.parse_expression(True, context.breakOnTokenText, True)

    # The script level comes from the function name.
    script_level = context.funcName[1 : len(context.funcName) - 5]
    return Node(type="styling", mode=parser.mode, scriptLevel=script_level, body=body)


def _mathml_builder(group: Any, style: Any) -> Any:
    new_style = style.with_level(_STYLE_MAP[group.scriptLevel])
    # The style here does not set a MathML script level. It only tracks the style level, in
    # case supsub or mathchoice needs to know it.
    inner = mml.build_expression(group.body, new_style)
    node = wrap_with_mstyle(inner)

    attr = _STYLE_ATTRIBUTES[group.scriptLevel]

    # Here is where we set the MathML script level.
    node.set_attribute("scriptlevel", attr[0])
    node.set_attribute("displaystyle", attr[1])

    return node


define_function(
    ["\\displaystyle", "\\textstyle", "\\scriptstyle", "\\scriptscriptstyle"],
    {"numArgs": 0, "allowedInText": True, "primitive": True},
    _handler,
    _mathml_builder,
    "styling",
)
