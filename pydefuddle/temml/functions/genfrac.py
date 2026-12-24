"""Port of upstream temml's ``src/functions/genfrac.js``."""

import math
from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_function, normalize_argument
from pydefuddle.temml.parse_node import assert_node_type
from pydefuddle.temml.units import calculate_size
from pydefuddle.temml.utils import js_number, js_string, num_to_str


def _adjust_style(function_size: str, original_style: Any) -> Any:
    """The style this fraction should be in, based on the function used."""
    levels = TABLES.StyleLevel
    style = original_style
    if function_size == "display":  # \dfrac or \cfrac
        # Get display style as a default. If the incoming style is sub/sup, use text size.
        new_size = levels["TEXT"] if style.level >= levels["SCRIPT"] else levels["DISPLAY"]
        style = style.with_level(new_size)
    elif function_size == "text" and style.level == levels["DISPLAY"]:
        # We're in a \tfrac but the incoming style is displaystyle.
        style = style.with_level(levels["TEXT"])
    elif function_size == "auto":
        style = style.increment_level()
    elif function_size == "script":
        style = style.with_level(levels["SCRIPT"])
    elif function_size == "scriptscript":
        style = style.with_level(levels["SCRIPTSCRIPT"])
    return style


def _mathml_builder(group: Any, style: Any) -> Any:
    style = _adjust_style(group.scriptLevel, style)

    # Chromium wrongly keeps shrinking fractions beyond scriptscriptlevel, so set an explicit
    # fraction depth for the levels it shrinks too far.
    numer = mml.build_group(group.numer, style)
    denom = mml.build_group(group.denom, style)
    if style.level == 3:
        numer.style["mathDepth"] = "2"
        numer.set_attribute("scriptlevel", "2")
        denom.style["mathDepth"] = "2"
        denom.set_attribute("scriptlevel", "2")

    node = mathml_tree.MathNode("mfrac", [numer, denom])

    if not group.hasBarLine:
        node.set_attribute("linethickness", "0px")
    elif group.barSize:
        rule_width = calculate_size(group.barSize, style)
        node.set_attribute("linethickness", num_to_str(rule_width.number) + rule_width.unit)

    if group.leftDelim is not None or group.rightDelim is not None:
        with_delims = []

        if group.leftDelim is not None:
            left_op = mathml_tree.MathNode("mo", [mathml_tree.TextNode(group.leftDelim.replace("\\", "", 1))])
            left_op.set_attribute("fence", "true")
            with_delims.append(left_op)

        with_delims.append(node)

        if group.rightDelim is not None:
            right_op = mathml_tree.MathNode("mo", [mathml_tree.TextNode(group.rightDelim.replace("\\", "", 1))])
            right_op.set_attribute("fence", "true")
            with_delims.append(right_op)

        node = mml.make_row(with_delims)

    if group.scriptLevel != "auto":
        node = mathml_tree.MathNode("mstyle", [node])
        node.set_attribute("displaystyle", "true" if group.scriptLevel == "display" else "false")
        node.set_attribute("scriptlevel", js_string(TABLES.scriptLevel.get(group.scriptLevel)))

    return node


def _styl_at(text: str) -> str | None:
    """``stylArray[Number(text)]``, which is ``undefined`` for anything but a valid index."""
    number = js_number(text)
    index = int(number) if number == number and number != math.inf and number != -math.inf else -1
    return TABLES.stylArray[index] if index == number and 0 <= index < len(TABLES.stylArray) else None


def _genfrac_handler(context: Any, args: list, opt_args: list) -> Node:
    func_name = context.funcName
    numer = args[0]
    denom = args[1]
    has_bar_line = False
    left_delim = None
    right_delim = None
    script_level = "auto"

    if func_name in ("\\cfrac", "\\dfrac", "\\frac", "\\tfrac"):
        has_bar_line = True
    elif func_name == "\\\\atopfrac":
        has_bar_line = False
    elif func_name in ("\\dbinom", "\\binom", "\\tbinom"):
        left_delim = "("
        right_delim = ")"
    elif func_name == "\\\\bracefrac":
        left_delim = "\\{"
        right_delim = "\\}"
    elif func_name == "\\\\brackfrac":
        left_delim = "["
        right_delim = "]"
    else:
        raise AssertionError("Unrecognized genfrac command")

    if func_name == "\\cfrac" or func_name.startswith("\\d"):
        script_level = "display"
    elif func_name.startswith("\\t"):
        script_level = "text"

    return Node(
        type="genfrac",
        mode=context.parser.mode,
        continued=False,
        numer=numer,
        denom=denom,
        hasBarLine=has_bar_line,
        leftDelim=left_delim,
        rightDelim=right_delim,
        scriptLevel=script_level,
        barSize=None,
    )


define_function(
    [
        "\\cfrac",
        "\\dfrac",
        "\\frac",
        "\\tfrac",
        "\\dbinom",
        "\\binom",
        "\\tbinom",
        "\\\\atopfrac",  # can't be entered directly
        "\\\\bracefrac",
        "\\\\brackfrac",  # ditto
    ],
    {"numArgs": 2, "allowedInArgument": True},
    _genfrac_handler,
    _mathml_builder,
    "genfrac",
)


def _infix_handler(context: Any, args: list, opt_args: list) -> Node:
    func_name = context.funcName
    replace_with = {
        "\\over": "\\frac",
        "\\choose": "\\binom",
        "\\atop": "\\\\atopfrac",
        "\\brace": "\\\\bracefrac",
        "\\brack": "\\\\brackfrac",
    }.get(func_name)
    if replace_with is None:
        raise AssertionError("Unrecognized infix genfrac command")
    return Node(type="infix", mode=context.parser.mode, replaceWith=replace_with, token=context.token)


# Infix generalized fractions. These are not rendered directly; the parser replaces them
# immediately with one of the variants above.
define_function(
    ["\\over", "\\choose", "\\atop", "\\brace", "\\brack"],
    {"numArgs": 0, "infix": True},
    _infix_handler,
    None,
    "infix",
)


def _delim_from_value(delim_string: str) -> str | None:
    delim = None
    if len(delim_string) > 0:
        delim = delim_string
        delim = None if delim == "." else delim
    return delim


def _genfrac_full_handler(context: Any, args: list, opt_args: list) -> Node:
    numer = args[4]
    denom = args[5]

    # Look into the parse nodes to get the desired delimiters.
    left_node = normalize_argument(args[0])
    left_delim = _delim_from_value(left_node.text) if left_node.type == "atom" and left_node.family == "open" else None
    right_node = normalize_argument(args[1])
    right_delim = (
        _delim_from_value(right_node.text) if right_node.type == "atom" and right_node.family == "close" else None
    )

    bar_node = assert_node_type(args[2], "size")
    bar_size = None
    if bar_node.isBlank:
        # \genfrac treats an empty size group as a signal to use a standard bar size, where
        # \above would see size 0 and omit the bar.
        has_bar_line = True
    else:
        bar_size = bar_node.value
        has_bar_line = bar_size.number > 0

    # Find out whether we want displaystyle, textstyle and so on.
    script_level = "auto"
    styl = args[3]
    if styl.type == "ordgroup":
        if len(styl.body) > 0:
            text_ord = assert_node_type(styl.body[0], "textord")
            script_level = _styl_at(text_ord.text)
    else:
        styl = assert_node_type(styl, "textord")
        script_level = _styl_at(styl.text)

    return Node(
        type="genfrac",
        mode=context.parser.mode,
        numer=numer,
        denom=denom,
        continued=False,
        hasBarLine=has_bar_line,
        barSize=bar_size,
        leftDelim=left_delim,
        rightDelim=right_delim,
        scriptLevel=script_level,
    )


define_function(
    ["\\genfrac"],
    {
        "numArgs": 6,
        "allowedInArgument": True,
        "argTypes": ["math", "math", "size", "text", "math", "math"],
    },
    _genfrac_full_handler,
    _mathml_builder,
    "genfrac",
)


def _above_handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(
        type="infix",
        mode=context.parser.mode,
        replaceWith="\\\\abovefrac",
        barSize=assert_node_type(args[0], "size").value,
        token=context.token,
    )


# \above is an infix fraction that also defines a fraction bar size.
define_function(["\\above"], {"numArgs": 1, "argTypes": ["size"], "infix": True}, _above_handler, None, "infix")


def _abovefrac_handler(context: Any, args: list, opt_args: list) -> Node:
    numer = args[0]
    bar_size = assert_node_type(args[1], "infix").barSize
    if not bar_size:
        raise AssertionError("Expected non-null, but got " + str(bar_size))
    denom = args[2]

    return Node(
        type="genfrac",
        mode=context.parser.mode,
        numer=numer,
        denom=denom,
        continued=False,
        hasBarLine=bar_size.number > 0,
        barSize=bar_size,
        leftDelim=None,
        rightDelim=None,
        scriptLevel="auto",
    )


define_function(
    ["\\\\abovefrac"],
    {"numArgs": 3, "argTypes": ["math", "size", "math"]},
    _abovefrac_handler,
    _mathml_builder,
    "genfrac",
)
