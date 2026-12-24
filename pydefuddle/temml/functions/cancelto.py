"""Port of upstream temml's ``src/functions/cancelto.js``."""

from typing import Any

from pydefuddle._js import js_re
from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function
from pydefuddle.temml.utils import SMALLS, is_character_box, js_string

_TALL_BODY = js_re(r"/[f∫∑]/")


def _handler(context: Any, args: list, opt_args: list) -> Node:
    body = args[1]
    return Node(
        type="cancelto",
        mode=context.parser.mode,
        body=body,
        to=args[0],
        isCharacterBox=is_character_box(body),
    )


def _mathml_builder(group: Any, style: Any) -> Any:
    from_node = mathml_tree.MathNode("mrow", [mml.build_group(group.body, style)], ["ff-narrow"])  # A zero-width mrow.
    # The arrow goes in a node written after the content, so that it overlays the content.
    phantom = mathml_tree.MathNode("mphantom", [mml.build_group(group.body, style)])
    arrow = mathml_tree.MathNode("mrow", [phantom], ["tml-cancelto"])
    arrow.style["color"] = style.color
    if group.isCharacterBox and js_string(group.body.body[0].text) in SMALLS:
        arrow.style["left"] = "0.1em"
        arrow.style["width"] = "90%"
    node = mathml_tree.MathNode("mrow", [from_node, arrow], ["menclose"])
    if not group.isCharacterBox or _TALL_BODY.test(js_string(group.body.body[0].text)):
        # Add 0.2em space to the right of the content, to make room for the arrowhead.
        phantom.style["paddingRight"] = "0.2em"
    else:
        phantom.style["padding"] = "0.5ex 0.1em 0 0"
        strut = mathml_tree.MathNode("mspace", [])
        strut.set_attribute("height", "0.85em")
        from_node.children.append(strut)

    # The "to" value goes above and to the right of the arrow. A dummy node with the same
    # height as the "from" content gives it the right vertical alignment.
    if group.isCharacterBox:
        dummy_node = mathml_tree.MathNode("mspace", [])
        dummy_node.set_attribute("height", "1em")
    else:
        # A zero-width phantom of the body, so that it does not affect horizontal spacing.
        zero_width_node = mathml_tree.MathNode("mpadded", [mml.build_group(group.body, style)])
        zero_width_node.set_attribute("width", "0.1px")  # Not 0: WebKit would omit it.
        dummy_node = mathml_tree.MathNode("mphantom", [zero_width_node])
    to_node = mml.build_group(group.to, style)
    to_node.style["color"] = style.color
    zero_width_to_node = mathml_tree.MathNode("mpadded", [to_node])
    if not group.isCharacterBox or _TALL_BODY.test(js_string(group.body.body[0].text)):
        w = mathml_tree.MathNode("mspace", [])
        w.set_attribute("width", "0.2em")
        zero_width_to_node.children.insert(0, w)
    zero_width_to_node.set_attribute("width", "0.1px")  # Not 0: WebKit would hide it.
    mover = mathml_tree.MathNode("mover", [dummy_node, zero_width_to_node])
    # Fix Firefox positioning.
    nudge_left = mathml_tree.MathNode("mrow", [], ["ff-nudge-left"])
    return mathml_tree.new_document_fragment([mml.make_row([node, mover]), nudge_left])


define_function(["\\cancelto"], {"numArgs": 2}, _handler, _mathml_builder, "cancelto")
