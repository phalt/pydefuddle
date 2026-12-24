"""Port of upstream temml's ``src/functions/text.js``, non-mathy text, possibly in a font."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml._nodes import Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_function, ordargument

_TEXT_FONT_WEIGHTS = {"\\textbf": "textbf", "\\textmd": "textmd"}
_TEXT_FONT_SHAPES = {"\\textit": "textit", "\\textup": "textup"}


def _style_with_font(group: Any, style: Any) -> Any:
    font = group.font
    # Is the argument a font family or a font style?
    if not font:
        return style
    if TABLES.textFontFamilies.get(font):
        return style.with_text_font_family(TABLES.textFontFamilies[font])
    if _TEXT_FONT_WEIGHTS.get(font):
        return style.with_text_font_weight(_TEXT_FONT_WEIGHTS[font])
    if font == "\\emph":
        return (
            style.with_text_font_shape("textup")
            if style.font_shape == "textit"
            else style.with_text_font_shape("textit")
        )
    return style.with_text_font_shape(_TEXT_FONT_SHAPES.get(font))


def _handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="text", mode=context.parser.mode, body=ordargument(args[0]), font=context.funcName)


def _mathml_builder(group: Any, style: Any) -> Any:
    new_style = _style_with_font(group, style)
    mrow = mml.build_expression_row(group.body, new_style)
    return mml.consolidate_text(mrow)


define_function(
    [
        # Font families
        "\\text",
        "\\textrm",
        "\\textsf",
        "\\texttt",
        "\\textnormal",
        "\\textsc",
        # Font weights
        "\\textbf",
        "\\textmd",
        # Font shapes
        "\\textit",
        "\\textup",
        "\\emph",
    ],
    {"numArgs": 1, "argTypes": ["text"], "allowedInArgument": True, "allowedInText": True},
    _handler,
    _mathml_builder,
    "text",
)
