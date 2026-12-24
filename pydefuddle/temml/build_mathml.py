"""Port of upstream temml's ``src/buildMathML.js``, which turns a parse tree into a MathML tree."""

from typing import Any

from pydefuddle.temml import mathml_tree
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import MATHML_GROUP_BUILDERS
from pydefuddle.temml.dom_tree import AnchorNode
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.linebreaking import set_line_breaks
from pydefuddle.temml.mathml_tree import DocumentFragment, MathNode, TextNode
from pydefuddle.temml.symbols import symbols


def make_text(text: str, mode: str, style: Any = None) -> mathml_tree.TextNode:
    """A symbol as a MathML text node, with the replacement from the symbol table."""
    entry = symbols()[mode].get(text)
    if (
        entry
        and entry.get("replace")
        and ord(text[0]) != 0xD835
        and not (
            text in TABLES.ligatures
            and style is not None
            and ((style.font_family and style.font_family[4:6] == "tt") or (style.font and style.font[4:6] == "tt"))
        )
    ):
        text = entry["replace"]
    return mathml_tree.TextNode(text)


def _copy_char(new_row: Any, child: Any) -> None:
    if not new_row.children or new_row.children[-1].type != "mtext":
        mtext = mathml_tree.MathNode("mtext", [mathml_tree.TextNode(child.children[0].text)])
        new_row.children.append(mtext)
    else:
        new_row.children[-1].children[0].text += child.children[0].text


def consolidate_text(mrow: Any) -> Any:
    """Join adjacent ``<mtext>`` elements into one, where possible."""
    if mrow.type not in ("mrow", "mstyle"):
        return mrow
    if not mrow.children:
        return mrow  # empty group, e.g. \text{}
    new_row = mathml_tree.MathNode("mrow")
    for child in mrow.children:
        if child.type == "mtext" and len(child.attributes) == 0:
            _copy_char(new_row, child)
        elif child.type == "mrow":
            # Check the children of an mrow as well. One level only, no recursion.
            can_consolidate = True
            for grand_child in child.children:
                if grand_child.type != "mtext" or len(child.attributes) != 0:
                    can_consolidate = False
                    break
            if can_consolidate:
                for grand_child in child.children:
                    _copy_char(new_row, grand_child)
            else:
                new_row.children.append(child)
        else:
            new_row.children.append(child)
    for mtext in new_row.children:
        if mtext.type == "mtext":
            # Firefox does not render a space at either end of an <mtext> string, so replace a
            # leading or trailing space with a no-break space.
            if mtext.children[0].text[:1] == " ":
                mtext.children[0].text = "\u00a0" + mtext.children[0].text[1:]
            length = len(mtext.children[0].text)
            if length > 0 and mtext.children[0].text[length - 1] == " ":
                mtext.children[0].text = mtext.children[0].text[:-1] + "\u00a0"
            for key, value in mrow.attributes.items():
                mtext.attributes[key] = value
    if len(new_row.children) == 1 and new_row.children[0].type == "mtext":
        return new_row.children[0]  # A consolidated <mtext>
    return new_row


def make_row(body: list[Any], semisimple: bool = False) -> Any:
    """The nodes wrapped in an ``<mrow>``, unless there is exactly one."""
    if len(body) == 1 and not isinstance(body[0], DocumentFragment):
        return body[0]
    if not semisimple and body:
        # Suppress spacing on <mo> nodes at both ends of the row.
        if isinstance(body[0], MathNode) and body[0].type == "mo" and not body[0].attributes.get("fence"):
            body[0].attributes["lspace"] = "0em"
            body[0].attributes["rspace"] = "0em"
        end = len(body) - 1
        if isinstance(body[end], MathNode) and body[end].type == "mo" and not body[end].attributes.get("fence"):
            body[end].attributes["lspace"] = "0em"
            body[end].attributes["rspace"] = "0em"
    return mathml_tree.MathNode("mrow", body)


def _is_number_punctuation(group: Any) -> bool:
    """A dot renders as ``<mi>.</mi>``, and a braced comma as a separator ``<mo>``."""
    if not group:
        return False
    if group.type == "mi" and len(group.children) == 1:
        child = group.children[0]
        return isinstance(child, TextNode) and child.text == "."
    elif group.type == "mtext" and len(group.children) == 1:
        child = group.children[0]
        return isinstance(child, TextNode) and child.text == "\u2008"  # punctuation space
    elif (
        group.type == "mo"
        and len(group.children) == 1
        and group.get_attribute("separator") == "true"
        and group.get_attribute("lspace") == "0em"
        and group.get_attribute("rspace") == "0em"
    ):
        child = group.children[0]
        return isinstance(child, TextNode) and child.text == ","
    else:
        return False


def _is_comma(expression: list[Any], i: int) -> bool:
    node = expression[i]
    following_node = expression[i + 1]
    # Don't consolidate if there is a space after the comma.
    return bool(
        (node.type == "atom" and node.text == ",")
        and node.loc
        and following_node.loc
        and node.loc.end == following_node.loc.start
    )


def _is_rel(item: Any) -> bool:
    return (item.type == "atom" and item.family == "rel") or (item.type == "mclass" and item.mclass == "mrel")


def build_expression(expression: list[Any], style: Any, semisimple: bool = False) -> list[Any]:
    """The nodes built, with the spacing chores upstream does along the way."""
    if not semisimple and len(expression) == 1:
        group = build_group(expression[0], style)
        if isinstance(group, MathNode) and group.type == "mo":
            # TeX writers often put an operator by itself inside braces to suppress its spacing.
            group.set_attribute("lspace", "0em")
            group.set_attribute("rspace", "0em")
        return [group]

    groups: list[Any] = []
    group_array = [build_group(item, style) for item in expression]
    last_group = None

    for i, group in enumerate(group_array):
        # Suppress spacing between adjacent relations
        if i < len(expression) - 1 and _is_rel(expression[i]) and _is_rel(expression[i + 1]):
            group.set_attribute("rspace", "0em")
        if i > 0 and _is_rel(expression[i]) and _is_rel(expression[i - 1]):
            group.set_attribute("lspace", "0em")

        # Concatenate numbers
        if group.type == "mn" and last_group is not None and last_group.type == "mn":
            last_group.children.extend(group.children)
            continue
        elif _is_number_punctuation(group) and last_group is not None and last_group.type == "mn":
            # Concatenate <mn>...</mn> followed by <mi>.</mi>
            last_group.children.extend(group.children)
            continue
        elif (
            last_group is not None
            and last_group.type == "mn"
            and i < len(group_array) - 1
            and group_array[i + 1].type == "mn"
            and _is_comma(expression, i)
        ):
            last_group.children.extend(group.children)
            continue
        elif group.type == "mn" and _is_number_punctuation(last_group):
            # Concatenate <mi>.</mi> followed by <mn>...</mn>
            group.children = [*last_group.children, *group.children]
            groups.pop()
        elif (
            group.type in ("msup", "msub")
            and len(group.children) >= 1
            and last_group is not None
            and (last_group.type == "mn" or _is_number_punctuation(last_group))
        ):
            # Put the preceding <mn>...</mn> or <mi>.</mi> inside the base of the script.
            base = group.children[0]
            if isinstance(base, MathNode) and base.type == "mn" and last_group is not None:
                base.children = [*last_group.children, *base.children]
                groups.pop()
        groups.append(group)
        last_group = group
    return groups


def build_expression_row(expression: list[Any], style: Any, semisimple: bool = False) -> Any:
    return make_row(build_expression(expression, style, semisimple), semisimple)


def build_group(group: Any, style: Any) -> Any:
    """The MathML node for one parse node, from the builder registered for its type."""
    if not group:
        return mathml_tree.MathNode("mrow")
    builder = MATHML_GROUP_BUILDERS.get(group.type)
    if builder:
        return builder(group, style)
    raise ParseError("Got group of unknown type: '" + str(group.type) + "'")


def _glue() -> mathml_tree.MathNode:
    return mathml_tree.MathNode("mtd", [], [], {"padding": "0", "width": "50%"})


def _get_label(parent: Any) -> str | None:
    for node in parent.children:
        if node.type and node.type in TABLES.labelContainers:
            if node.classes and node.classes[0] == "tml-label":
                return node.label
            label = _get_label(node)
            if label:
                return label
        elif not node.type:
            label = _get_label(node)
            if label:
                return label
    return None


def _tagged_expression(expression: Any, tag: Any, style: Any, leqno: bool) -> mathml_tree.MathNode:
    tag = build_expression_row(tag[0].body, style)
    tag = consolidate_text(tag)  # tag is now an <mtext> element
    tag.classes.append("tml-tag")  # to be available for \ref

    label = _get_label(expression)  # from a \label{} function
    expression = mathml_tree.MathNode("mtd", [expression])
    row_array = [_glue(), expression, _glue()]
    row_array[0 if leqno else 2].children.append(tag)
    mtr = mathml_tree.MathNode("mtr", row_array, ["tml-tageqn"])
    if label:
        mtr.set_attribute("id", label)
    table = mathml_tree.MathNode("mtable", [mtr])
    table.style["width"] = "100%"
    table.set_attribute("displaystyle", "true")
    return table


def build_mathml(tree: list[Any], tex_expression: str, style: Any, settings: Any) -> Any:
    """A full parse tree as a MathML tree."""
    # Strip off the outer tag wrapper for the processing below.
    tag = None
    if len(tree) == 1 and tree[0].type == "tag":
        tag = tree[0].tag
        tree = tree[0].body

    expression = build_expression(tree, style)

    if len(expression) == 1 and isinstance(expression[0], AnchorNode):
        return expression[0]

    wrap = "none" if (settings.display_mode or settings.annotate) else settings.wrap

    n1 = None if len(expression) == 0 else expression[0]
    if len(expression) == 1 and tag is None and isinstance(n1, MathNode):
        wrapper = expression[0]
    else:
        wrapper = set_line_breaks(expression, wrap, settings.display_mode)

    if tag:
        wrapper = _tagged_expression(wrapper, tag, style, settings.leqno)

    if settings.annotate:
        # Build a TeX annotation of the source
        annotation = mathml_tree.MathNode("annotation", [mathml_tree.TextNode(tex_expression)])
        annotation.set_attribute("encoding", "application/x-tex")
        wrapper = mathml_tree.MathNode("semantics", [wrapper, annotation])

    math = mathml_tree.MathNode("math", [wrapper])

    if settings.xml:
        math.set_attribute("xmlns", "http://www.w3.org/1998/Math/MathML")
    if settings.display_mode:
        math.set_attribute("display", "block")
        math.style["display"] = "block math"  # necessary in Chromium
        # Firefox and Safari do not recognize display: "block math", so set a class too.
        math.classes = ["tml-display"]
    return math
