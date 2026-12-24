"""Port of upstream temml's ``src/linebreaking.js``.

Browsers support neither hard nor soft line breaks in MathML, so temml simulates a hard break
with an ``<mtable>`` of one row per line, and a soft break by ending an ``<mrow>`` after each
top-level binary or relational operator.
"""

from typing import Any

from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import prop
from pydefuddle.temml.mathml_tree import DocumentFragment


def set_line_breaks(expression: list[Any], wrap_mode: str, is_display_mode: bool) -> Any:
    mtrs = []
    mrows: list[Any] = []
    block: list[Any] = []
    num_top_level_equals = 0
    i = 0
    while i < len(expression):
        while isinstance(expression[i], DocumentFragment):
            expression[i : i + 1] = expression[i].children  # Expand the fragment.
        node = expression[i]
        if node.attributes and node.attributes.get("linebreak") == "newline":
            # A hard line break. Create a <mtr> for the current block.
            if block:
                mrows.append(mathml_tree.MathNode("mrow", block))
            mrows.append(node)
            block = []
            mtd = mathml_tree.MathNode("mtd", mrows)
            mtd.style["textAlign"] = "left"
            mtrs.append(mathml_tree.MathNode("mtr", [mtd]))
            mrows = []
            i += 1
            continue
        block.append(node)
        if (
            node.type
            and node.type == "mo"
            and len(node.children) == 1
            and not node.attributes.get("form") == "prefix"  # unary operators
            and "movablelimits" not in node.attributes
        ):
            ch = prop(node.children[0], "text")
            if wrap_mode == "=" and ch == "=":
                num_top_level_equals += 1
                if num_top_level_equals > 1:
                    block.pop()
                    # Start a new block. (Insert a soft linebreak.)
                    mrows.append(mathml_tree.MathNode("mrow", block))
                    block = [node]
            elif wrap_mode == "tex":
                # Check whether the following node is a \nobreak text node, e.g. "~"
                nxt = expression[i + 1] if i < len(expression) - 1 else None
                glue_is_free_of_nobreak = True
                if not (nxt is not None and nxt.type == "mtext" and nxt.attributes.get("linebreak") == "nobreak"):
                    # We may need to start a new block. First, put any post-operator glue on
                    # the same line as the operator.
                    for j in range(i + 1, len(expression)):
                        nd = expression[j]
                        if nd.type and nd.type == "mspace" and not nd.attributes.get("linebreak") == "newline":
                            block.append(nd)
                            i += 1
                            if nd.attributes and nd.attributes.get("linebreak") == "nobreak":
                                glue_is_free_of_nobreak = False
                        else:
                            break
                if glue_is_free_of_nobreak:
                    # Start a new block. (Insert a soft linebreak.)
                    mrows.append(mathml_tree.MathNode("mrow", block))
                    block = []
        i += 1
    if block:
        mrows.append(mathml_tree.MathNode("mrow", block))
    if mtrs:
        mtd = mathml_tree.MathNode("mtd", mrows)
        mtd.style["textAlign"] = "left"
        mtrs.append(mathml_tree.MathNode("mtr", [mtd]))
        mtable = mathml_tree.MathNode("mtable", mtrs)
        if not is_display_mode:
            mtable.set_attribute("columnalign", "left")
            mtable.set_attribute("rowspacing", "0em")
        return mtable
    return mathml_tree.new_document_fragment(mrows)
