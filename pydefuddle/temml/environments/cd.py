"""Port of upstream temml's ``src/environments/cd.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_function
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.parse_node import assert_symbol_node_type


def _new_cell() -> Node:
    """An empty cell, to be filled below with parse nodes."""
    return Node(type="styling", body=[], mode="math", scriptLevel="display")


def _is_start_of_arrow(node: Any) -> bool:
    return node.type == "textord" and node.text == "@"


def _is_label_end(node: Any, end_char: str) -> bool:
    return node.type in ("mathord", "atom") and node.text == end_char


def _cd_arrow(arrow_char: str, labels: list, parser: Any) -> Any:
    """A parse tree of an arrow and its labels, much like a macro expansion."""
    func_name = TABLES.cdArrowFunctionName[arrow_char]
    if func_name in ("\\\\cdrightarrow", "\\\\cdleftarrow"):
        return parser.call_function(func_name, [labels[0]], [labels[1]])
    if func_name in ("\\uparrow", "\\downarrow"):
        left_label = parser.call_function("\\\\cdleft", [labels[0]], [])
        bare_arrow = Node(type="atom", text=func_name, mode="math", family="rel")
        sized_arrow = parser.call_function("\\Big", [bare_arrow], [])
        right_label = parser.call_function("\\\\cdright", [labels[1]], [])
        arrow_group = Node(
            type="ordgroup",
            mode="math",
            body=[left_label, sized_arrow, right_label],
            semisimple=True,
        )
        return parser.call_function("\\\\cdparent", [arrow_group], [])
    if func_name == "\\\\cdlongequal":
        return parser.call_function("\\\\cdlongequal", [], [])
    if func_name == "\\Vert":
        arrow = Node(type="textord", text="\\Vert", mode="math")
        return parser.call_function("\\Big", [arrow], [])
    return Node(type="textord", text=" ", mode="math")


def parse_cd(parser: Any) -> Node:
    # The array's parse nodes, with \\ temporarily mapped to \cr.
    parsed_rows: list[list] = []
    parser.gullet.begin_group()
    parser.gullet.macros.set("\\cr", "\\\\\\relax")
    parser.gullet.begin_group()
    while True:
        parsed_rows.append(parser.parse_expression(False, "\\\\"))
        parser.gullet.end_group()
        parser.gullet.begin_group()
        nxt = parser.fetch().text
        if nxt in ("&", "\\\\"):
            parser.consume()
        elif nxt == "\\end":
            if len(parsed_rows[-1]) == 0:
                parsed_rows.pop()  # final row ended in \\
            break
        else:
            raise ParseError("Expected \\\\ or \\cr or \\end", parser.next_token)

    row: list = []
    body = [row]

    # Collect the parse nodes into cells and arrows.
    for i, row_nodes in enumerate(parsed_rows):
        cell = _new_cell()

        j = 0
        while j < len(row_nodes):
            if not _is_start_of_arrow(row_nodes[j]):
                # A parse node that is not an arrow goes into a cell.
                cell.body.append(row_nodes[j])
            else:
                # Node j is an "@", the start of an arrow. Push the cell into the row first.
                row.append(cell)

                # The character after "@" defines the arrow type.
                j += 1
                arrow_char = assert_symbol_node_type(row_nodes[j]).text

                # Two empty label nodes, which may or may not be used.
                labels = [
                    Node(type="ordgroup", mode="math", body=[]),
                    Node(type="ordgroup", mode="math", body=[]),
                ]

                if arrow_char in "=|." and arrow_char != "":
                    # @=, @| and @. take no labels, so there is nothing to do here.
                    pass
                elif arrow_char in "<>AV" and arrow_char != "":
                    # @>>>, @<<<, @AAA and @VVV each take two optional labels, as in
                    # @>{optional label}>{optional label}>
                    for label_num in range(2):
                        in_label = True
                        for k in range(j + 1, len(row_nodes)):
                            if _is_label_end(row_nodes[k], arrow_char):
                                in_label = False
                                j = k
                                break
                            if _is_start_of_arrow(row_nodes[k]):
                                raise ParseError(
                                    "Missing a " + arrow_char + " character to complete a CD arrow.",
                                    row_nodes[k],
                                )

                            labels[label_num].body.append(row_nodes[k])
                        if in_label:
                            # _is_label_end never returned true.
                            raise ParseError(
                                "Missing a " + arrow_char + " character to complete a CD arrow.",
                                row_nodes[j],
                            )
                else:
                    raise ParseError('Expected one of "<>AV=|." after @.')

                # Join the arrow to its labels, wrapped in a styling node.
                row.append(_cd_arrow(arrow_char, labels, parser))
                # In CD's syntax, cells are implicit: everything that is not an arrow is
                # collected into a cell, so start an empty one for the coming parse nodes.
                cell = _new_cell()
            j += 1
        if i % 2 == 0:
            # An even-numbered row is cell, arrow, cell, arrow, ... cell, and the last cell is
            # not yet pushed into the row.
            row.append(cell)
        else:
            # An odd-numbered row is vertical arrow, empty cell, ... vertical arrow, so remove
            # the empty cell placed at the start of the row.
            if row:
                row.pop(0)
        row = []
        body.append(row)
    body.pop()

    # End row group
    parser.gullet.end_group()
    # End array group defining \\
    parser.gullet.end_group()

    return Node(
        type="array",
        mode="math",
        body=body,
        tags=None,
        labels=[""] * (len(body) + 1),
        envClasses=["jot", "cd"],
        cols=[],
        hLinesBeforeRow=[[] for _ in range(len(body) + 1)],
    )


# The functions below are not for general use. They are here only for the {CD} environment, to
# place labels next to vertical arrows. Horizontal arrows reuse the extensible arrows.


def _cdlabel_handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="cdlabel", mode=context.parser.mode, side=context.funcName[4:], label=args[0])


def _cdlabel_builder(group: Any, style: Any) -> Any:
    if len(group.label.body) == 0:
        return mathml_tree.MathNode("mrow", style)  # empty label
    # Abuse an <mtable> to create vertically centered content.
    mrow = mml.build_group(group.label, style)
    if group.side == "left":
        mrow.classes.append("tml-shift-left")
    mtd = mathml_tree.MathNode("mtd", [mrow])
    mtd.style["padding"] = "0"
    mtr = mathml_tree.MathNode("mtr", [mtd])
    mtable = mathml_tree.MathNode("mtable", [mtr])
    label = mathml_tree.MathNode("mpadded", [mtable])
    # A zero-width label centers the arrow under the corner cell.
    label.set_attribute("width", "0.1px")  # Not 0: WebKit would hide it.
    label.set_attribute("displaystyle", "false")
    label.set_attribute("scriptlevel", "1")
    return label


define_function(["\\\\cdleft", "\\\\cdright"], {"numArgs": 1}, _cdlabel_handler, _cdlabel_builder, "cdlabel")


def _cdparent_handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="cdlabelparent", mode=context.parser.mode, fragment=args[0])


def _cdparent_builder(group: Any, style: Any) -> Any:
    return mathml_tree.MathNode("mrow", [mml.build_group(group.fragment, style)])


define_function(["\\\\cdparent"], {"numArgs": 1}, _cdparent_handler, _cdparent_builder, "cdlabelparent")
