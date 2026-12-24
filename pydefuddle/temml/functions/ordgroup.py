"""Port of upstream temml's ``src/functions/ordgroup.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml.define import define_function_builders


def _mathml_builder(group: Any, style: Any) -> Any:
    return mml.build_expression_row(group.body, style, group.semisimple)


define_function_builders("ordgroup", _mathml_builder)
