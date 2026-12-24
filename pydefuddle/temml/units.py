"""Port of upstream temml's ``src/units.js``."""

from typing import Any

from pydefuddle.temml._nodes import Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.utils import js_round


def valid_unit(unit: Any) -> bool:
    if not isinstance(unit, str):
        unit = unit.unit
    return unit in TABLES.validUnits


def em_scale(style_level: int) -> float:
    return [1, 0.7, 0.5][max(style_level - 1, 0)]


def calculate_size(size_value: Any, style: Any) -> Node:
    """A ``size`` parse node as a CSS value."""
    number = size_value.number
    if style.max_size[0] < 0 and number > 0:
        return Node(number=0, unit="em")
    unit = size_value.unit
    pt_per_unit = TABLES.ptPerUnit
    if unit in ("mm", "cm", "in", "px"):
        num_in_css_pts = number * pt_per_unit[unit]
        if num_in_css_pts > style.max_size[1]:
            return Node(number=style.max_size[1], unit="pt")
        return Node(number=number, unit=unit)  # absolute CSS units
    if unit in ("em", "ex"):
        # In TeX, em and ex do not change size in \scriptstyle.
        if unit == "ex":
            number *= 0.431
        number = min(number / em_scale(style.level), style.max_size[0])
        return Node(number=js_round(number), unit="em")
    if unit == "bp":
        if number > style.max_size[1]:
            number = style.max_size[1]
        return Node(number=number, unit="pt")  # TeX bp is a CSS pt
    if unit in ("pt", "pc", "dd", "cc", "nd", "nc", "sp"):
        number = min(number * pt_per_unit[unit], style.max_size[1])
        return Node(number=js_round(number), unit="pt")
    if unit == "mu":
        number = min(number / 18, style.max_size[0])
        return Node(number=js_round(number), unit="em")
    raise ParseError("Invalid unit: '" + unit + "'")
