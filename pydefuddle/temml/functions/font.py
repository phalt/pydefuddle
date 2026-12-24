"""Port of upstream temml's ``src/functions/font.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node, prop
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_function, normalize_argument
from pydefuddle.temml.replace import variant_char
from pydefuddle.temml.utils import js_is_nan


def _is_long_variable_name(group: Any, font: str) -> bool:
    if font not in TABLES.varNameFonts or not group.body or group.body.type != "ordgroup" or len(group.body.body) == 1:
        return False
    if group.body.body[0].type != "mathord":
        return False
    for item in group.body.body[1:]:
        parse_node_type = item.type
        if not (parse_node_type == "mathord" or (parse_node_type == "textord" and not js_is_nan(item.text))):
            return False
    return True


def _mathml_builder(group: Any, style: Any) -> Any:
    font = group.font
    new_style = style.with_font(font)
    math_group = mml.build_group(group.body, new_style)

    if len(math_group.children) == 0:
        return math_group  # empty group, e.g. \mathrm{}
    if font == "boldsymbol" and math_group.type in ("mo", "mpadded", "mrow"):
        math_group.style["fontWeight"] = "bold"
        return math_group
    # Check whether the elements can be consolidated into a single <mi> element.
    if _is_long_variable_name(group, font):
        # This is a \mathrm{…} or \mathit{…} group. It gets special treatment.
        mi = (
            math_group.children[0].children[0]
            if prop(math_group.children[0].children[0], "children")
            else math_group.children[0]
        )
        mi.attributes.pop("mathvariant", None)
        for child in math_group.children[1:]:
            mi.children[0].text += (
                child.children[0].children[0].text if prop(child.children[0], "children") else child.children[0].text
            )
        if font == "mathit":
            # A long <mi> element is normally rendered in upright font, so to get italic each
            # character is converted to the corresponding italic character.
            mi.children[0].text = "".join(variant_char(c, "italic") for c in mi.children[0].text)
            return mi
        # Otherwise the font is "mathrm". Wrap in a <mpadded> to prevent a Firefox spacing bug.
        mpadded = mathml_tree.MathNode("mpadded", [mi])
        mpadded.set_attribute("lspace", "0")
        return mpadded
    can_consolidate = math_group.children[0].type == "mo"
    for child in math_group.children[1:]:
        if child.type == "mo" and font == "boldsymbol":
            child.style["fontWeight"] = "bold"
        if child.type != "mi":
            can_consolidate = False
        local_variant = (child.attributes and child.attributes.get("mathvariant")) or ""
        if local_variant != "normal":
            can_consolidate = False
    if not can_consolidate:
        return math_group
    # Consolidate the <mi> elements.
    mi = math_group.children[0]
    for child in math_group.children[1:]:
        mi.children.append(child.children[0])
    if mi.attributes.get("mathvariant") and mi.attributes["mathvariant"] == "normal":
        # Work around a Firefox bug that renders spurious space around a
        # <mi mathvariant="normal">: insert a zero-width space and wrap in an mrow.
        bogus = mathml_tree.MathNode("mtext", mathml_tree.TextNode("\u200b"))
        return mathml_tree.MathNode("mrow", [bogus, mi])
    return mi


def _handler(context: Any, args: list, opt_args: list) -> Node:
    body = normalize_argument(args[0])
    func = context.funcName
    if func in TABLES.fontAliases:
        func = TABLES.fontAliases[func]
    return Node(type="font", mode=context.parser.mode, font=func[1:], body=body)


define_function(
    [
        # styles
        "\\mathrm",
        "\\mathit",
        "\\mathbf",
        "\\mathnormal",
        "\\up@greek",
        "\\boldsymbol",
        # families
        "\\mathbb",
        "\\mathcal",
        "\\mathfrak",
        "\\mathscr",
        "\\mathsf",
        "\\mathsfit",
        "\\mathtt",
        # aliases
        "\\Bbb",
        "\\bm",
        "\\bold",
        "\\frak",
    ],
    {"numArgs": 1, "allowedInArgument": True},
    _handler,
    _mathml_builder,
    "font",
)


def _old_font_handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    mode = parser.mode
    body = parser.parse_expression(True, context.breakOnTokenText, True)
    font_style = f"math{context.funcName[1:]}"

    return Node(
        type="font",
        mode=mode,
        font=font_style,
        body=Node(type="ordgroup", mode=parser.mode, body=body),
    )


# Old font changing functions
define_function(
    ["\\rm", "\\sf", "\\tt", "\\bf", "\\it", "\\cal"],
    {"numArgs": 0, "allowedInText": True},
    _old_font_handler,
    _mathml_builder,
    "font",
)
