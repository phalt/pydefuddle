"""Port of upstream temml's ``src/functions/accent.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree, stretchy
from pydefuddle.temml._nodes import Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_function, normalize_argument
from pydefuddle.temml.utils import SMALLS


def _mathml_builder(group: Any, style: Any) -> Any:
    accent_node = (
        stretchy.accent_node(group)
        if group.isStretchy
        else mathml_tree.MathNode("mo", [mml.make_text(group.label, group.mode)])
    )
    if not group.isStretchy:
        accent_node.set_attribute("stretchy", "false")  # Keep Firefox from stretching \check
    if group.label != "\\vec":
        accent_node.style["mathDepth"] = "0"  # not scriptstyle
        # Don't use accent="true"; MathML Core eliminates a needed space.
    tag = "munder" if group.label == "\\c" else "mover"
    needs_wbk_vert_shift = group.label in TABLES.needsWebkitVerticalShift
    if (
        tag == "mover"
        and group.mode == "math"
        and (not group.isStretchy)
        and group.base.text
        and len(group.base.text) == 1
    ):
        text = group.base.text
        is_vec = group.label == "\\vec"
        vec_postfix = "-vec" if is_vec == "\\vec" else ""
        if is_vec:
            accent_node.classes.append("tml-vec")  # Firefox sizing of \vec arrow
        wbk_postfix = "-vec" if is_vec else ("-acc" if needs_wbk_vert_shift else "")
        if text in TABLES.smallNudge:
            accent_node.classes.append(f"chr-sml{vec_postfix}")
            accent_node.classes.append(f"wbk-sml{wbk_postfix}")
        elif text in TABLES.mediumNudge:
            accent_node.classes.append(f"chr-med{vec_postfix}")
            accent_node.classes.append(f"wbk-med{wbk_postfix}")
        elif text in TABLES.largeNudge:
            accent_node.classes.append(f"chr-lrg{vec_postfix}")
            accent_node.classes.append(f"wbk-lrg{wbk_postfix}")
        elif is_vec:
            accent_node.classes.append("wbk-vec")
        elif needs_wbk_vert_shift:
            accent_node.classes.append("wbk-acc")
    elif needs_wbk_vert_shift:
        accent_node.classes.append("wbk-acc")  # text-mode accents
    return mathml_tree.MathNode(tag, [mml.build_group(group.base, style), accent_node])


def _handler(context: Any, args: list, opt_args: list) -> Node:
    base = normalize_argument(args[0])
    is_stretchy = context.funcName not in TABLES.nonStretchyAccents
    return Node(type="accent", mode=context.parser.mode, label=context.funcName, isStretchy=is_stretchy, base=base)


define_function(
    [
        "\\acute",
        "\\grave",
        "\\ddot",
        "\\dddot",
        "\\ddddot",
        "\\tilde",
        "\\bar",
        "\\breve",
        "\\check",
        "\\hat",
        "\\vec",
        "\\dot",
        "\\mathring",
        "\\overparen",
        "\\widecheck",
        "\\widehat",
        "\\wideparen",
        "\\widetilde",
        "\\overrightarrow",
        "\\overleftarrow",
        "\\Overrightarrow",
        "\\overleftrightarrow",
        "\\overgroup",
        "\\overleftharpoon",
        "\\overrightharpoon",
    ],
    {"numArgs": 1},
    _handler,
    _mathml_builder,
    "accent",
)


def _text_handler(context: Any, args: list, opt_args: list) -> Node:
    base = normalize_argument(args[0])
    mode = context.parser.mode

    combining_char = TABLES.combiningChar
    if (
        mode == "text"
        and base.text
        and len(base.text) == 1
        and context.funcName in combining_char
        and base.text in SMALLS
    ):
        # Return a combining accent character
        return Node(type="textord", mode="text", text=base.text + combining_char[context.funcName])
    if context.funcName == "\\c" and mode == "text" and base.text and len(base.text) == 1:
        return Node(type="textord", mode="text", text=base.text + "\u0327")  # combining cedilla
    return Node(type="accent", mode=mode, label=context.funcName, isStretchy=False, base=base)


define_function(
    ["\\'", "\\`", "\\^", "\\~", "\\=", "\\c", "\\u", "\\.", '\\"', "\\r", "\\H", "\\v"],
    {"numArgs": 1, "allowedInText": True, "allowedInMath": True, "argTypes": ["primitive"]},
    _text_handler,
    _mathml_builder,
    "accent",
)
