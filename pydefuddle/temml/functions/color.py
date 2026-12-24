"""Port of upstream temml's ``src/functions/color.js``."""

from typing import Any

from pydefuddle._js import js_re, trim
from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_function, ordargument
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.parse_node import assert_node_type
from pydefuddle.temml.utils import js_number, to_fixed

_HTML_REGEX = js_re(r"/^(#[a-f0-9]{3}|#?[a-f0-9]{6})$/i")
_HTML_OR_NAME_REGEX = js_re(r"/^(#[a-f0-9]{3}|#?[a-f0-9]{6}|[a-z]+)$/i")
_RGB_REGEX = js_re(r"/^ *\d{1,3} *(?:, *\d{1,3} *){2}$/")
_LOWER_RGB_REGEX = js_re(r"/^ *[10](?:\.\d*)? *(?:, *[10](?:\.\d*)? *){2}$/")
_XCOLOR_HTML_REGEX = js_re(r"/^[a-f0-9]{6}$/i")

_LATIN_NAME_REGEX = js_re(r"/^[A-Za-z]+$/")


def _to_hex(num: int) -> str:
    text = format(num, "x")
    if len(text) == 1:
        text = "0" + text
    return text


def color_from_spec(model: str, spec: str) -> str:
    color = ""
    if model == "HTML":
        if not _HTML_REGEX.test(spec):
            raise ParseError("Invalid HTML input.")
        color = spec
    elif model == "RGB":
        if not _RGB_REGEX.test(spec):
            raise ParseError("Invalid RGB input.")
        for part in spec.split(","):
            color += _to_hex(int(js_number(trim(part))))
    else:
        if not _LOWER_RGB_REGEX.test(spec):
            raise ParseError("Invalid rbg input.")
        for part in spec.split(","):
            num = js_number(trim(part))
            if num > 1:
                raise ParseError("Color rgb input must be < 1.")
            color += _to_hex(int(js_number(to_fixed(num * 255, 0))))
    if color[0:1] != "#":
        color = "#" + color
    return color


def validate_color(color: str, macros: Any, token: Any) -> str:
    macro_name = f"\\\\color@{color}"  # from \definecolor
    if not _HTML_OR_NAME_REGEX.match(color):
        raise ParseError("Invalid color: '" + color + "'", token)
    # A 6-digit HTML color spec is allowed without a leading "#", as in the xcolor package's
    # HTML color model. The regex above misses every predefined color name.
    if _XCOLOR_HTML_REGEX.test(color):
        return "#" + color
    if color[0:1] == "#":
        return color
    if macros.has(macro_name):
        color = macros.get(macro_name).tokens[0].text
    elif TABLES.xcolors.get(color):
        color = TABLES.xcolors[color]
    return color


def _mathml_builder(group: Any, style: Any) -> Any:
    # In LaTeX, color is not supposed to change the spacing of any node, so rather than wrap
    # the group in an <mstyle>, apply the color to each node and return a document fragment.
    expr = mml.build_expression(group.body, style.with_color(group.color))
    if len(expr) == 0:
        expr.append(mathml_tree.MathNode("mrow"))
    for e in expr:
        e.style["color"] = group.color
    return mathml_tree.new_document_fragment(expr)


def _color_of(context: Any, args: list, opt_args: list) -> str:
    model = opt_args[0] and assert_node_type(opt_args[0], "raw").string
    if model:
        spec = assert_node_type(args[0], "raw").string
        return color_from_spec(model, spec)
    return validate_color(assert_node_type(args[0], "raw").string, context.parser.gullet.macros, context.token)


def _textcolor_handler(context: Any, args: list, opt_args: list) -> Node:
    color = _color_of(context, args, opt_args)
    return Node(
        type="color",
        mode=context.parser.mode,
        color=color,
        isTextColor=True,
        body=ordargument(args[1]),
    )


define_function(
    ["\\textcolor"],
    {
        "numArgs": 2,
        "numOptionalArgs": 1,
        "allowedInText": True,
        "argTypes": ["raw", "raw", "original"],
    },
    _textcolor_handler,
    _mathml_builder,
    "color",
)


def _color_handler(context: Any, args: list, opt_args: list) -> Node:
    color = _color_of(context, args, opt_args)
    # Parse out the implicit body that should be colored.
    body = context.parser.parse_expression(True, context.breakOnTokenText, True)

    return Node(type="color", mode=context.parser.mode, color=color, isTextColor=False, body=body)


define_function(
    ["\\color"],
    {"numArgs": 1, "numOptionalArgs": 1, "allowedInText": True, "argTypes": ["raw", "raw"]},
    _color_handler,
    _mathml_builder,
    "color",
)


def _definecolor_handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    name = assert_node_type(args[0], "raw").string
    if not _LATIN_NAME_REGEX.test(name):
        raise ParseError("Color name must be latin letters.", context.token)
    model = assert_node_type(args[1], "raw").string
    if model not in ("HTML", "RGB", "rgb"):
        raise ParseError("Color model must be HTML, RGB, or rgb.", context.token)
    spec = assert_node_type(args[2], "raw").string
    color = color_from_spec(model, spec)
    parser.gullet.macros.set(f"\\\\color@{name}", Node(tokens=[Node(text=color)], numArgs=0))
    return Node(type="internal", mode=parser.mode)


# \definecolor has no mathmlBuilder; its whole point is to set a macro.
define_function(
    ["\\definecolor"],
    {"numArgs": 3, "allowedInText": True, "argTypes": ["raw", "raw", "raw"]},
    _definecolor_handler,
    None,
    "color",
)
