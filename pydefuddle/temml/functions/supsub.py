"""Port of upstream temml's ``src/functions/supsub.js``.

A group with a super- or subscript sometimes lets its inner element place the scripts instead
of placing them itself.
"""

from typing import Any

from pydefuddle._js import js_re
from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_function_builders

_SYMBOL_REGEX = js_re(r"/^m(over|under|underover)$/")

# From the KaTeX font metrics, identify letters that encroach on a superscript.
_SMALL_PAD = "DHKLUcegorsuvxyzΠΥΨαδηιμνοτυχϵ"
_MEDIUM_PAD = "BCEFGIMNOPQRSTXZlpqtwΓΘΞΣΦΩβεζθξρςφψϑϕϱ"
_LARGE_PAD = "AJdfΔΛ"


def _mathml_builder(group: Any, style: Any) -> Any:
    display_level = TABLES.StyleLevel["DISPLAY"]
    # Is the inner group a relevant horizontal brace or bracket?
    is_bracket = False
    is_over = None
    append_apply_function = False
    append_space = False
    needs_leading_space = False

    if group.base and group.base.type == "horizBracket":
        is_sup = bool(group.sup)
        if is_sup == group.base.isOver:
            is_bracket = True
            is_over = group.base.isOver

    if group.base and not group.stack and group.base.type in ("op", "operatorname"):
        group.base.parentIsSupSub = True
        append_apply_function = not group.base.symbol
        append_space = append_apply_function and not group.isFollowedByDelimiter
        needs_leading_space = group.base.needsLeadingSpace

    children = (
        [mml.build_group(group.base.body[0], style)]
        if group.stack and len(group.base.body) == 1
        else [mml.build_group(group.base, style)]
    )

    # Scripts should not shrink beyond MathML scriptlevel 2, which is temml level 3, but
    # Chromium keeps shrinking them, so set the level explicitly.
    child_style = style.in_sub_or_sup()
    if group.sub:
        sub = mml.build_group(group.sub, child_style)
        if style.level == 3:
            sub.set_attribute("scriptlevel", "2")
        children.append(sub)

    if group.sup:
        sup = mml.build_group(group.sup, child_style)
        if style.level == 3:
            sup.set_attribute("scriptlevel", "2")
        if group.base and group.base.text and len(group.base.text) == 1:
            # Make an italic correction on the superscript.
            text = group.base.text
            if text in _SMALL_PAD:
                sup.classes.append("tml-sml-pad")
            elif text in _MEDIUM_PAD:
                sup.classes.append("tml-med-pad")
            elif text in _LARGE_PAD:
                sup.classes.append("tml-lrg-pad")
        children.append(sup)

    if is_bracket:
        node_type = "mover" if is_over else "munder"
    elif not group.sub:
        base = group.base
        if base and base.type == "op" and base.limits and (style.level == display_level or base.alwaysHandleSupSub):
            node_type = "mover"
        elif (
            base
            and base.type == "operatorname"
            and base.alwaysHandleSupSub
            and (base.limits or style.level == display_level)
        ):
            node_type = "mover"
        else:
            node_type = "msup"
    elif not group.sup:
        base = group.base
        if group.stack:
            node_type = "munder"
        elif base and base.type == "op" and base.limits and (style.level == display_level or base.alwaysHandleSupSub):
            node_type = "munder"
        elif (
            base
            and base.type == "operatorname"
            and base.alwaysHandleSupSub
            and (base.limits or style.level == display_level)
        ):
            node_type = "munder"
        else:
            node_type = "msub"
    else:
        base = group.base
        if (
            base
            and ((base.type == "op" and base.limits) or base.type == "multiscript")
            and (style.level == display_level or base.alwaysHandleSupSub)
        ):
            node_type = "munderover"
        elif (
            base
            and base.type == "operatorname"
            and base.alwaysHandleSupSub
            and (style.level == display_level or base.limits)
        ):
            node_type = "munderover"
        else:
            node_type = "msubsup"

    node = mathml_tree.MathNode(node_type, children)
    if append_apply_function:
        # Append an <mo>&ApplyFunction;</mo>.
        operator = mathml_tree.MathNode("mo", [mml.make_text("\u2061", "text")])
        if needs_leading_space:
            space = mathml_tree.MathNode("mspace")
            space.set_attribute("width", "0.1667em")  # thin space
            node = mathml_tree.new_document_fragment([space, node, operator])
        else:
            node = mathml_tree.new_document_fragment([node, operator])
        if append_space:
            space = mathml_tree.MathNode("mspace")
            space.set_attribute("width", "0.1667em")  # thin space
            node.children.append(space)
    elif _SYMBOL_REGEX.test(node_type):
        # Wrap in a <mrow>, or Firefox stretchy parens will not stretch to include limits.
        node = mathml_tree.MathNode("mrow", [node])

    return node


define_function_builders("supsub", _mathml_builder)
