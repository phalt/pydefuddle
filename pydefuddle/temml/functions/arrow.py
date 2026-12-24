"""Port of upstream temml's ``src/functions/arrow.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree, stretchy
from pydefuddle.temml._nodes import Node, length, prop
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_function
from pydefuddle.temml.units import em_scale
from pydefuddle.temml.utils import js_truthy, num_to_str, to_fixed


def padding(width: Any) -> mathml_tree.MathNode:
    node = mathml_tree.MathNode("mspace")
    node.set_attribute("width", (width if isinstance(width, str) else num_to_str(width)) + "em")
    return node


def _padded_node(group: Any, lspace: Any = 0.3, rspace: Any = 0, must_smash: bool = False) -> Any:
    if group is None and rspace == 0:
        return padding(lspace)
    row = [group] if group else []
    if lspace != 0:
        row.insert(0, padding(lspace))
    if (rspace if isinstance(rspace, int | float) else float(rspace)) > 0:
        row.append(padding(rspace))
    if must_smash:
        # Used for the bottom arrow in a {CD} environment
        mpadded = mathml_tree.MathNode("mpadded", row)
        mpadded.set_attribute("height", "0.1px")  # Don't use 0. WebKit would hide it.
        return mpadded
    return mathml_tree.MathNode("mrow", row)


def _label_size(size: Any, script_level: int) -> float:
    return float(size) / em_scale(script_level)


def munderover_node(f_name: str, body: Any, below: Any, style: Any) -> Any:
    arrow_node = stretchy.mathml_node(f_name)
    # Is this the short part of a mhchem equilibrium arrow?
    is_eq = f_name[1:3] == "eq"
    if f_name[1:2] == "x":
        min_width = "1.75"  # mathtools extensible arrows are ≥ 1.75em long
    elif f_name[2:4] == "cd":
        min_width = "3.0"  # cd package arrows
    elif is_eq:
        min_width = "1.0"  # The shorter harpoon of a mhchem equilibrium arrow
    else:
        min_width = "2.0"  # other mhchem arrows
    arrow_node.set_attribute("lspace", "0")
    arrow_node.set_attribute("rspace", "0.5em" if is_eq else "0")

    # MathML sets <munderover> labels to scriptlevel, so adjust the label dimensions to match.
    label_style = style.with_level(2 if style.level < 2 else 3)
    min_arrow_width = _label_size(min_width, label_style.level)
    # The dummy node will be inside a <mover> inside a <mover>, so at scriptlevel 3.
    dummy_width = _label_size(min_width, 3)
    empty_label = _padded_node(None, to_fixed(min_arrow_width, 4), 0)
    dummy_node = _padded_node(None, to_fixed(dummy_width, 4), 0)
    # The arrow is a little longer than the label. Set a spacer length.
    space = to_fixed(_label_size(0 if is_eq else 0.3, label_style.level), 4)
    upper_node = None
    lower_node = None

    got_upper = (
        js_truthy(body)
        and js_truthy(body.body)
        # \\hphantom, then visible content
        and (js_truthy(prop(body.body, "body")) or (length(body.body) or 0) > 0)
    )
    if got_upper:
        label = mml.build_group(body, label_style)
        must_smash = f_name in ("\\\\cdrightarrow", "\\\\cdleftarrow")
        label = _padded_node(label, space, space, must_smash)
        # Firefox does not support minsize, so stack an invisible node on top of the label; its
        # width serves as a min-width.
        upper_node = mathml_tree.MathNode("mover", [label, dummy_node])
    got_lower = (
        js_truthy(below)
        and js_truthy(below.body)
        and (js_truthy(prop(below.body, "body")) or (length(below.body) or 0) > 0)
    )
    if got_lower:
        label = mml.build_group(below, label_style)
        label = _padded_node(label, space, space)
        lower_node = mathml_tree.MathNode("munder", [label, dummy_node])

    if not got_upper and not got_lower:
        node = mathml_tree.MathNode("mover", [arrow_node, empty_label])
    elif got_upper and got_lower:
        node = mathml_tree.MathNode("munderover", [arrow_node, lower_node, upper_node])
    elif got_upper:
        node = mathml_tree.MathNode("mover", [arrow_node, upper_node])
    else:
        node = mathml_tree.MathNode("munder", [arrow_node, lower_node])
    if min_width == "3.0":
        node.style["height"] = "1em"  # CD environment
    node.set_attribute("accent", "false")  # Necessary for MS Word
    return node


def _x_arrow_handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="xArrow", mode=context.parser.mode, name=context.funcName, body=args[0], below=opt_args[0])


def _x_arrow_builder(group: Any, style: Any) -> Any:
    # Build the arrow and its labels, then create operator spacing for a relation.
    node = munderover_node(group.name, group.body, group.below, style)
    return mathml_tree.MathNode("mrow", [padding(0.2778), node, padding(0.2778)])


define_function(
    [
        "\\xleftarrow",
        "\\xrightarrow",
        "\\xLeftarrow",
        "\\xRightarrow",
        "\\xleftrightarrow",
        "\\xLeftrightarrow",
        "\\xhookleftarrow",
        "\\xhookrightarrow",
        "\\xmapsto",
        "\\xrightharpoondown",
        "\\xrightharpoonup",
        "\\xleftharpoondown",
        "\\xleftharpoonup",
        "\\xlongequal",
        "\\xtwoheadrightarrow",
        "\\xtwoheadleftarrow",
        "\\xtofrom",  # expfeil
        "\\xleftrightharpoons",  # mathtools
        "\\xrightleftharpoons",  # mathtools
        # The next 7 functions are here only to support mhchem
        "\\yields",
        "\\yieldsLeft",
        "\\mesomerism",
        "\\longrightharpoonup",
        "\\longleftharpoondown",
        "\\yieldsLeftRight",
        "\\chemequilibrium",
        # The next 3 functions are here only to support the {CD} environment.
        "\\\\cdrightarrow",
        "\\\\cdleftarrow",
        "\\\\cdlongequal",
    ],
    {"numArgs": 1, "numOptionalArgs": 1},
    _x_arrow_handler,
    _x_arrow_builder,
    "xArrow",
)


def _stacked_arrow_handler(context: Any, args: list, opt_args: list) -> Node:
    lower_arrow_body = Node(type="hphantom", mode=context.parser.mode, body=args[0]) if args[0] else None
    upper_arrow_below = Node(type="hphantom", mode=context.parser.mode, body=opt_args[0]) if opt_args[0] else None
    return Node(
        type="stackedArrow",
        mode=context.parser.mode,
        name=context.funcName,
        body=args[0],
        upperArrowBelow=upper_arrow_below,
        lowerArrowBody=lower_arrow_body,
        below=opt_args[0],
    )


def _stacked_arrow_builder(group: Any, style: Any) -> Any:
    top_label = TABLES.arrowComponent[group.name][0]
    bot_label = TABLES.arrowComponent[group.name][1]
    top_arrow = munderover_node(top_label, group.body, group.upperArrowBelow, style)
    bot_arrow = munderover_node(bot_label, group.lowerArrowBody, group.below, style)

    raise_node = mathml_tree.MathNode("mpadded", [top_arrow])
    raise_node.set_attribute("voffset", "0.3em")
    raise_node.set_attribute("height", "+0.3em")
    raise_node.set_attribute("depth", "-0.3em")
    # One of the arrows gets near-zero width, so the other keeps the same horizontal alignment.
    if group.name == "\\equilibriumLeft":
        bot_node = mathml_tree.MathNode("mpadded", [bot_arrow])
        bot_node.set_attribute("width", "0.5em")
        wrapper = mathml_tree.MathNode("mpadded", [padding(0.2778), bot_node, raise_node, padding(0.2778)])
    else:
        raise_node.set_attribute("width", "0.5em" if group.name == "\\equilibriumRight" else "0")
        wrapper = mathml_tree.MathNode("mpadded", [padding(0.2778), raise_node, bot_arrow, padding(0.2778)])

    wrapper.set_attribute("voffset", "-0.18em")
    wrapper.set_attribute("height", "-0.18em")
    wrapper.set_attribute("depth", "+0.18em")
    return wrapper


# Math fonts have no single glyph for these two mhchem functions, so stack a pair of harpoons.
define_function(
    ["\\equilibriumRight", "\\equilibriumLeft"],
    {"numArgs": 1, "numOptionalArgs": 1},
    _stacked_arrow_handler,
    _stacked_arrow_builder,
    "stackedArrow",
)
