"""Port of upstream temml's ``src/functions/hbox.js``.

``\\hbox`` exists for compatibility with LaTeX functions that act on a box. It only sets the
script level to \\textstyle and prevents a soft line break.
"""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml._nodes import Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_function, ordargument


def _handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="hbox", mode=context.parser.mode, body=ordargument(args[0]))


def _mathml_builder(group: Any, style: Any) -> Any:
    new_style = style.with_level(TABLES.StyleLevel["TEXT"])
    mrow = mml.build_expression_row(group.body, new_style)
    return mml.consolidate_text(mrow)


define_function(
    ["\\hbox"],
    {"numArgs": 1, "argTypes": ["hbox"], "allowedInArgument": True, "allowedInText": False},
    _handler,
    _mathml_builder,
    "hbox",
)
