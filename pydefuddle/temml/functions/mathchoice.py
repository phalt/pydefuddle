"""Port of upstream temml's ``src/functions/mathchoice.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml._nodes import Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_function, ordargument


def _choose_style(group: Any, style: Any) -> Any:
    levels = TABLES.StyleLevel
    if style.level == levels["DISPLAY"]:
        return group.display
    if style.level == levels["TEXT"]:
        return group.text
    if style.level == levels["SCRIPT"]:
        return group.script
    if style.level == levels["SCRIPTSCRIPT"]:
        return group.scriptscript
    return group.text


def _handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(
        type="mathchoice",
        mode=context.parser.mode,
        display=ordargument(args[0]),
        text=ordargument(args[1]),
        script=ordargument(args[2]),
        scriptscript=ordargument(args[3]),
    )


def _mathml_builder(group: Any, style: Any) -> Any:
    return mml.build_expression_row(_choose_style(group, style), style)


define_function(["\\mathchoice"], {"numArgs": 4, "primitive": True}, _handler, _mathml_builder, "mathchoice")
