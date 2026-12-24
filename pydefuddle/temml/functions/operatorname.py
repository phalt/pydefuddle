"""Port of upstream temml's ``src/functions/operatorname.js``.

Unlike most builders, this one handles "supsub" as well as "operatorname", because
``\\operatorname*`` can affect super- and subscripting.
"""

from typing import Any

from pydefuddle._js import js_re
from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function, ordargument
from pydefuddle.temml.functions.delimiter import is_delimiter
from pydefuddle.temml.functions.kern import space_character
from pydefuddle.temml.functions.op import ORD_TYPES
from pydefuddle.temml.utils import js_number

_MINUS = js_re(r"/\u2212/")
_ASTERISK = js_re(r"/\u2217/")


def _mathml_builder(group: Any, style: Any) -> Any:
    expression = mml.build_expression(group.body, style.with_font("mathrm"))

    # Is the expression a string, or has it something like a fraction?
    is_all_string = True  # default
    for i, item in enumerate(expression):
        node = item
        if isinstance(node, mathml_tree.MathNode):
            if (
                node.type in ("mrow", "mpadded")
                and len(node.children) == 1
                and isinstance(node.children[0], mathml_tree.MathNode)
            ):
                node = node.children[0]
            elif (
                node.type == "mrow"
                and len(node.children) == 2
                and isinstance(node.children[0], mathml_tree.MathNode)
                and isinstance(node.children[1], mathml_tree.MathNode)
                and node.children[1].type == "mspace"
                and not node.children[1].attributes.get("width")
                and len(node.children[1].children) == 0
            ):
                # Work around a Firefox bug that applies spacing to an <mi mathvariant="normal">.
                node = node.children[0]
            if node.type in ("mi", "mn", "ms", "mtext"):
                pass  # Do nothing yet.
            elif node.type == "mspace":
                if node.attributes.get("width"):
                    width = node.attributes["width"].replace("em", "", 1)
                    ch = space_character(js_number(width))
                    if ch == "":
                        is_all_string = False
                    else:
                        expression[i] = mathml_tree.MathNode("mtext", [mathml_tree.TextNode(ch)])
            elif node.type == "mo":
                child = node.children[0] if node.children else None
                if len(node.children) == 1 and isinstance(child, mathml_tree.TextNode):
                    child.text = _ASTERISK.replace(_MINUS.replace(child.text, "-"), "*")
                else:
                    is_all_string = False
            else:
                is_all_string = False
        else:
            is_all_string = False

    if is_all_string:
        # Write a single TextNode instead of multiple nested tags.
        word = "".join(node.to_text() for node in expression)
        expression = [mathml_tree.TextNode(word)]
    elif (
        len(expression) == 1
        and expression[0].type in ("mover", "munder")
        and expression[0].children[0].type in ("mi", "mtext")
    ):
        expression[0].children[0].type = "mi"
        if group.parentIsSupSub:
            return mathml_tree.MathNode("mrow", expression)
        operator = mathml_tree.MathNode("mo", [mml.make_text("\u2061", "text")])
        return mathml_tree.new_document_fragment([expression[0], operator])

    if is_all_string:
        wrapper = mathml_tree.MathNode("mi", expression)
        if len(expression[0].text) == 1:
            wrapper.set_attribute("mathvariant", "normal")
    else:
        wrapper = mathml_tree.MathNode("mrow", expression)

    if not group.parentIsSupSub:
        # Append an <mo>&ApplyFunction;</mo>.
        operator = mathml_tree.MathNode("mo", [mml.make_text("\u2061", "text")])
        fragment = [wrapper, operator]
        if group.needsLeadingSpace:
            # LaTeX gives operator spacing, but an <mi> gets ord spacing, so add a leading space.
            space = mathml_tree.MathNode("mspace")
            space.set_attribute("width", "0.1667em")  # thin space
            fragment.insert(0, space)
        if not group.isFollowedByDelimiter:
            trail = mathml_tree.MathNode("mspace")
            trail.set_attribute("width", "0.1667em")  # thin space
            fragment.append(trail)
        return mathml_tree.new_document_fragment(fragment)

    return wrapper


def _handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    prev_atom_type = parser.prev_atom_type
    nxt = parser.gullet.future().text
    return Node(
        type="operatorname",
        mode=parser.mode,
        body=ordargument(args[0]),
        alwaysHandleSupSub=context.funcName == "\\operatornamewithlimits",
        limits=False,
        parentIsSupSub=False,
        isFollowedByDelimiter=is_delimiter(nxt),
        needsLeadingSpace=len(prev_atom_type) > 0 and prev_atom_type in ORD_TYPES,
    )


define_function(
    ["\\operatorname@", "\\operatornamewithlimits"],
    {"numArgs": 1, "allowedInArgument": True},
    _handler,
    _mathml_builder,
    "operatorname",
)
