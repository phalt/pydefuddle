"""Port of upstream temml's ``src/functions/enclose.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_function
from pydefuddle.temml.functions.color import color_from_spec, validate_color
from pydefuddle.temml.parse_node import assert_node_type


def _mathml_builder(group: Any, style: Any) -> Any:
    tag = "mrow" if group.label in TABLES.boxTags else "menclose"
    node = mathml_tree.MathNode(tag, [mml.build_group(group.body, style)])
    label = group.label
    if label == "\\overline":
        node.set_attribute("notation", "top")  # for Firefox and WebKit
        node.classes.append("tml-overline")  # for Chromium
    elif label == "\\underline":
        node.set_attribute("notation", "bottom")
        node.classes.append("tml-underline")
    elif label == "\\cancel":
        node.set_attribute("notation", "updiagonalstrike")
        node.children.append(mathml_tree.MathNode("mrow", [], ["tml-cancel", "upstrike"]))
    elif label == "\\bcancel":
        node.set_attribute("notation", "downdiagonalstrike")
        node.children.append(mathml_tree.MathNode("mrow", [], ["tml-cancel", "downstrike"]))
    elif label == "\\sout":
        node.set_attribute("notation", "horizontalstrike")
        node.children.append(mathml_tree.MathNode("mrow", [], ["tml-cancel", "sout"]))
    elif label == "\\xcancel":
        node.set_attribute("notation", "updiagonalstrike downdiagonalstrike")
        node.children.append(mathml_tree.MathNode("mrow", [], ["tml-cancel", "tml-xcancel"]))
    elif label == "\\longdiv":  # cancelto has its own module
        node.set_attribute("notation", "longdiv")
        node.classes.append("longdiv-top")
        node.children.append(mathml_tree.MathNode("mrow", [], ["longdiv-arc"]))
    elif label == "\\phase":
        node.set_attribute("notation", "phasorangle")
        node.classes.append("phasor-bottom")
        node.children.append(mathml_tree.MathNode("mrow", [], ["phasor-angle"]))
    elif label == "\\textcircled":
        node.set_attribute("notation", "circle")
        node.classes.append("circle-pad")
        node.children.append(mathml_tree.MathNode("mrow", [], ["textcircle"]))
    elif label == "\\angl":
        node.set_attribute("notation", "actuarial")
        node.classes.append("actuarial")
    elif label == "\\boxed":
        # \newcommand{\boxed}[1]{\fbox{\m@th$\displaystyle#1$}} from amsmath.sty
        node.style["padding"] = "3pt"
        node.style["border"] = "1px solid"
        node.set_attribute("scriptlevel", "0")
        node.set_attribute("displaystyle", "true")
    elif label == "\\fbox":
        node.set_attribute("notation", "box")
        node.classes.append("tml-fbox")
    elif label in ("\\fcolorbox", "\\colorbox"):
        # Not <menclose>: WebKit would show a radical.
        node.style["padding"] = "0.3em"  # 3 pt from LaTeX source2e for a 10pt font
        if label == "\\fcolorbox":
            node.style["border"] = "0.0667em solid " + str(group.borderColor)
    if group.backgroundColor:
        node.set_attribute("mathbackground", group.backgroundColor)
    return node


def _colorbox_handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    model = opt_args[0] and assert_node_type(opt_args[0], "raw").string
    if model:
        color = color_from_spec(model, assert_node_type(args[0], "raw").string)
    else:
        color = validate_color(assert_node_type(args[0], "raw").string, parser.gullet.macros, None)
    return Node(
        type="enclose",
        mode=parser.mode,
        label=context.funcName,
        backgroundColor=color,
        body=args[1],
    )


define_function(
    ["\\colorbox"],
    {"numArgs": 2, "numOptionalArgs": 1, "allowedInText": True, "argTypes": ["raw", "raw", "text"]},
    _colorbox_handler,
    _mathml_builder,
    "enclose",
)


def _fcolorbox_handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    model = opt_args[0] and assert_node_type(opt_args[0], "raw").string
    if model:
        # Upstream reads the first argument for both specs.
        border_spec = assert_node_type(args[0], "raw").string
        background_spec = assert_node_type(args[0], "raw").string
        border_color = color_from_spec(model, border_spec)
        background_color = color_from_spec(model, background_spec)
    else:
        border_color = validate_color(assert_node_type(args[0], "raw").string, parser.gullet.macros, None)
        background_color = validate_color(assert_node_type(args[1], "raw").string, parser.gullet.macros, None)
    return Node(
        type="enclose",
        mode=parser.mode,
        label=context.funcName,
        backgroundColor=background_color,
        borderColor=border_color,
        body=args[2],
    )


define_function(
    ["\\fcolorbox"],
    {
        "numArgs": 3,
        "numOptionalArgs": 1,
        "allowedInText": True,
        "argTypes": ["raw", "raw", "raw", "text"],
    },
    _fcolorbox_handler,
    _mathml_builder,
    "enclose",
)


def _fbox_handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="enclose", mode=context.parser.mode, label="\\fbox", body=args[0])


define_function(
    ["\\fbox"],
    {"numArgs": 1, "argTypes": ["hbox"], "allowedInText": True},
    _fbox_handler,
    None,
    "enclose",
)


def _label_handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="enclose", mode=context.parser.mode, label=context.funcName, body=args[0])


define_function(
    [
        "\\angl",
        "\\cancel",
        "\\bcancel",
        "\\xcancel",
        "\\overline",
        "\\boxed",
        "\\longdiv",
        "\\phase",
    ],
    {"numArgs": 1},
    _label_handler,
    _mathml_builder,
    "enclose",
)

define_function(["\\sout"], {"numArgs": 1, "allowedInText": True}, _label_handler, _mathml_builder, "enclose")

define_function(["\\underline"], {"numArgs": 1, "allowedInText": True}, _label_handler, _mathml_builder, "enclose")

define_function(
    ["\\textcircled"],
    {"numArgs": 1, "argTypes": ["text"], "allowedInArgument": True, "allowedInText": True},
    _label_handler,
    _mathml_builder,
    "enclose",
)
