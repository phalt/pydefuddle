"""Port of upstream temml's ``src/functions/pmb.js``.

In LaTeX, \\pmb simulates a bold font by typesetting three offset copies. This uses CSS
``font-weight: bold`` instead.
"""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function, ordargument
from pydefuddle.temml.mathml_tree import wrap_with_mstyle


def _handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="pmb", mode=context.parser.mode, body=ordargument(args[0]))


def _mathml_builder(group: Any, style: Any) -> Any:
    node = wrap_with_mstyle(mml.build_expression(group.body, style))
    node.set_attribute("style", "font-weight:bold")
    return node


define_function(["\\pmb"], {"numArgs": 1, "allowedInText": True}, _handler, _mathml_builder, "pmb")
