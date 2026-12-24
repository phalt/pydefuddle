"""Port of upstream temml's ``src/environments/array.js``."""

from typing import Any

from pydefuddle._js import js_re
from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_environment, define_function
from pydefuddle.temml.dom_tree import Span
from pydefuddle.temml.environments.border_tree import bordermatrix_parse_tree
from pydefuddle.temml.environments.cd import parse_cd
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.lexer import Token
from pydefuddle.temml.macros import string_from_arg
from pydefuddle.temml.parse_node import (
    assert_node_type,
    assert_symbol_node_type,
    check_symbol_node_type,
)
from pydefuddle.temml.units import calculate_size
from pydefuddle.temml.utils import js_is_nan, js_number, num_to_str, to_fixed

_SIZE_REGEX = js_re(r"/([-+]?) *(\d+(?:\.\d*)?|\.\d+) *([a-z]{2})/")


def _at(items: Any, index: int) -> Any:
    """``items[index]``, or ``None`` where upstream would read past the end."""
    return items[index] if items is not None and index < len(items) else None


def _get_hlines(parser: Any) -> list[bool]:
    """One entry per hline, true where the line is dashed."""
    hline_info: list[bool] = []
    parser.consume_spaces()
    nxt = parser.fetch().text
    if nxt == "\\relax":
        parser.consume()
        parser.consume_spaces()
        nxt = parser.fetch().text
    while nxt in ("\\hline", "\\hdashline"):
        parser.consume()
        hline_info.append(nxt == "\\hdashline")
        parser.consume_spaces()
        nxt = parser.fetch().text
    return hline_info


def _validate_ams_environment_context(context: Any) -> None:
    if not context.parser.settings.display_mode:
        raise ParseError(f"{{{context.envName}}} can be used only in display mode.")


def _array_gaps(macros: Any) -> tuple[Any, Any]:
    arraystretch = macros.get("\\arraystretch")
    if not isinstance(arraystretch, str):
        arraystretch = string_from_arg(arraystretch.tokens)
    arraystretch = None if js_is_nan(arraystretch) else js_number(arraystretch)
    arraycolsep_str = macros.get("\\arraycolsep")
    if not isinstance(arraycolsep_str, str):
        arraycolsep_str = string_from_arg(arraycolsep_str.tokens)
    match = _SIZE_REGEX.match(arraycolsep_str)
    arraycolsep = Node(number=js_number(match[1] + match[2]), unit=match[3]) if match else None
    return arraystretch, arraycolsep


def _check_cell_for_labels(cell: list) -> str:
    """The label of a \\tag{} the author wrote inside this cell."""
    row_label = ""
    for item in cell:
        if item.type == "label":
            if row_label:
                raise ParseError("Multiple \\labels in one row")
            row_label = item.string
    return row_label


def _get_auto_tag(name: str) -> bool | None:
    """Whether the rows of this environment are numbered, or ``None`` for no tags at all.

    True means automatic equation numbering, overridable by \\tag; False means tags are allowed
    on each row but there is no automatic numbering; None means a regular, not top-level array.
    This does not work for the "split" environment.
    """
    if "ed" not in name:
        return "*" not in name
    return None


def _style_properties(style: Any) -> dict[str, Any]:
    """The Style object's own properties, which upstream passes where a CSS style belongs."""
    return {
        "level": style.level,
        "color": style.color,
        "font": style.font,
        "fontFamily": style.font_family,
        "fontSize": style.font_size,
        "fontWeight": style.font_weight,
        "fontShape": style.font_shape,
        "maxSize": style.max_size,
    }


def _parse_array(parser: Any, payload: dict[str, Any], script_level: str | None = None) -> Node:
    """The body of the environment, with rows delimited by \\\\ and columns by &.

    The result is a nested list in row-major order with one group per cell. A ``script_level``
    of "text", "display" and so on casts each cell into that level.
    """
    cols = payload.get("cols")
    env_classes = payload.get("envClasses")
    auto_tag = payload.get("autoTag")
    single_row = payload.get("singleRow")
    empty_single_row = payload.get("emptySingleRow")
    max_num_cols = payload.get("maxNumCols")
    leqno = payload.get("leqno")

    end_token = "}" if env_classes and "bordermatrix" in env_classes else "\\end"
    parser.gullet.begin_group()
    if not single_row:
        # \cr is equivalent to \\ without the optional size argument.
        parser.gullet.macros.set("\\cr", "\\\\\\relax")

    # Start group for first cell
    parser.gullet.begin_group()

    row: list = []
    body = [row]
    row_gaps: list = []
    labels: list[str] = []

    h_lines_before_row: list[list[bool]] = []

    tags: list | None = [] if auto_tag is not None else None

    # amsmath uses \global\@eqnswtrue and \global\@eqnswfalse to say whether a row should have
    # an equation number. Simulate that with a \@eqnsw macro set to 1 or 0.
    def begin_row() -> None:
        if auto_tag:
            parser.gullet.macros.set("\\@eqnsw", "1", True)

    def end_row() -> None:
        if tags is not None:
            if parser.gullet.macros.get("\\df@tag"):
                tags.append(parser.subparse([Token("\\df@tag")]))
                parser.gullet.macros.set("\\df@tag", None, True)
            else:
                tags.append(bool(auto_tag) and parser.gullet.macros.get("\\@eqnsw") == "1")

    begin_row()

    # Test for \hline at the top of the array.
    h_lines_before_row.append(_get_hlines(parser))

    while True:
        # Parse each cell in its own group (namespace)
        cell_body = parser.parse_expression(False, "\\end" if single_row else "\\\\")
        parser.gullet.end_group()
        parser.gullet.begin_group()

        cell = Node(type="ordgroup", mode=parser.mode, body=cell_body, semisimple=True)
        row.append(cell)
        nxt = parser.fetch().text
        if nxt == "&":
            if max_num_cols and len(row) == max_num_cols:
                if "array" in env_classes:
                    if parser.settings.strict:
                        raise ParseError(
                            "Too few columns specified in the {array} column argument.",
                            parser.next_token,
                        )
                elif max_num_cols == 2:
                    raise ParseError("The split environment accepts no more than two columns", parser.next_token)
                else:
                    raise ParseError("The equation environment accepts only one column", parser.next_token)
            parser.consume()
        elif nxt == end_token:
            end_row()
            # Arrays terminate newlines with \crcr, which consumes a \cr if the last line is
            # empty. AMS environments keep the empty row if it is the only one.
            if len(row) == 1 and len(cell.body) == 0 and (len(body) > 1 or not empty_single_row):
                body.pop()
            labels.append(_check_cell_for_labels(cell.body))
            if len(h_lines_before_row) < len(body) + 1:
                h_lines_before_row.append([])
            break
        elif nxt == "\\\\":
            parser.consume()
            size = None
            if parser.gullet.future().text != " ":
                size = parser.parse_size_group(True)
            row_gaps.append(size.value if size else None)
            end_row()

            labels.append(_check_cell_for_labels(cell.body))

            # check for \hline(s) following the row separator
            h_lines_before_row.append(_get_hlines(parser))

            row = []
            body.append(row)
            begin_row()
        else:
            raise ParseError("Expected & or \\\\ or \\cr or " + end_token, parser.next_token)

    # End cell group
    parser.gullet.end_group()
    # End array group defining \cr
    parser.gullet.end_group()

    return Node(
        type="array",
        mode=parser.mode,
        body=body,
        cols=cols,
        rowGaps=row_gaps,
        hLinesBeforeRow=h_lines_before_row,
        envClasses=env_classes,
        autoTag=auto_tag,
        scriptLevel=script_level,
        tags=tags,
        labels=labels,
        leqno=leqno,
        arraystretch=payload.get("arraystretch"),
        arraycolsep=payload.get("arraycolsep"),
    )


def _d_cell_style(env_name: str) -> str:
    """Cells of an environment whose name starts with 'd' are set in display style."""
    return "display" if env_name[0:1] == "d" else "text"


def _glue(group: Any) -> Any:
    glue_node = mathml_tree.MathNode("mtd", [])
    glue_node.style = {"padding": "0", "width": "50%"}
    if "multline" in group.envClasses:
        glue_node.style["width"] = "7.5%"
    return glue_node


def _mathml_builder(group: Any, style: Any) -> Any:
    tbl = []
    num_rows = len(group.body)
    hlines = group.hLinesBeforeRow
    tag_is_present = bool(group.tags and any(group.tags))

    for i in range(num_rows):
        rw = group.body[i]
        row = []
        if group.scriptLevel == "text":
            cell_level = TABLES.StyleLevel["TEXT"]
        elif group.scriptLevel == "script":
            cell_level = TABLES.StyleLevel["SCRIPT"]
        else:
            cell_level = TABLES.StyleLevel["DISPLAY"]

        for j in range(len(rw)):
            mtd = mathml_tree.MathNode("mtd", [mml.build_group(rw[j], style.with_level(cell_level))])

            if "multline" in group.envClasses:
                align = "left" if i == 0 else ("right" if i == num_rows - 1 else "center")
                if align != "center":
                    mtd.classes.append("tml-" + align)
            row.append(mtd)
        num_columns = len(group.body[0])
        # Fill out a short row with empty <mtd> elements.
        for _ in range(num_columns - len(rw)):
            row.append(mathml_tree.MathNode("mtd", [], [], _style_properties(style)))
        if tag_is_present:
            tag = _at(group.tags, i)
            if tag is True:  # automatic numbering
                tag_element = mathml_tree.MathNode("mtext", [Span(["tml-eqn"])])
            elif tag is False:
                # \nonumber, \notag or a starred environment
                tag_element = mathml_tree.MathNode("mtext", [], [])
            else:  # manual \tag
                tag_element = mml.build_expression_row(tag[0].body, style.with_level(cell_level), True)
                tag_element = mml.consolidate_text(tag_element)
                tag_element.classes = ["tml-tag"]
            if tag_element:
                row.insert(0, _glue(group))
                row.append(_glue(group))
                if group.leqno:
                    row[0].children.append(tag_element)
                else:
                    row[-1].children.append(tag_element)
        mtr = mathml_tree.MathNode("mtr", row, [])
        label = group.labels.pop(0) if group.labels else None
        if label and group.tags and _at(group.tags, i):
            mtr.set_attribute("id", label)
            if isinstance(_at(group.tags, i), list):
                mtr.classes.append("tml-tageqn")

        # Write horizontal rules
        if i == 0 and len(hlines[0]) > 0:
            if len(hlines[0]) == 2:
                for cell in mtr.children:
                    cell.style["borderTop"] = "0.15em double"
            else:
                for cell in mtr.children:
                    cell.style["borderTop"] = "0.06em dashed" if hlines[0][0] else "0.06em solid"
        if len(hlines[i + 1]) > 0:
            if len(hlines[i + 1]) == 2:
                for cell in mtr.children:
                    cell.style["borderBottom"] = "0.15em double"
            else:
                for cell in mtr.children:
                    cell.style["borderBottom"] = "0.06em dashed" if hlines[i + 1][0] else "0.06em solid"

        # Check for the \hphantom cells that \bordermatrix writes.
        must_squash_row = True
        for item in mtr.children:
            child = item.children[0] if item.children else None
            if not (child and child.type == "mpadded" and child.attributes.get("height") == "0px"):
                must_squash_row = False
                break
        if must_squash_row:
            # All the cell contents are \hphantom, so squash the cell.
            mtr.classes.append("ff-squash")  # necessary in Firefox only
            for item in mtr.children:
                item.style["paddingTop"] = "0"
                item.style["paddingBottom"] = "0"

        tbl.append(mtr)

    if group.arraystretch and group.arraystretch != 1:
        # In LaTeX, \arraystretch is a factor applied to a 12pt strut height, which defines a
        # baseline to baseline distance. This approximates that.
        pad = num_to_str(1.4 * group.arraystretch - 0.8) + "ex"
        for mtr in tbl:
            for cell in mtr.children:
                cell.style["paddingTop"] = pad
                cell.style["paddingBottom"] = pad

    side_padding = None
    side_pad_unit = None
    if len(group.envClasses) > 0:
        if "abut" in group.envClasses:
            side_padding = "0"
        elif "cases" in group.envClasses:
            side_padding = "0"
        elif "small" in group.envClasses:
            side_padding = "0.1389"
        elif "cd" in group.envClasses:
            side_padding = "0.25"
        else:
            side_padding = "0.4"  # default side padding
        side_pad_unit = "em"
    if group.arraycolsep:
        array_side_pad = calculate_size(group.arraycolsep, style)
        side_padding = to_fixed(array_side_pad.number, 4)
        side_pad_unit = array_side_pad.unit
    if side_padding:
        num_cols = 0 if len(tbl) == 0 else len(tbl[0].children)

        def side_pad(j: int, hand: int) -> str:
            if j == 0 and hand == 0:
                return "0"
            if j == num_cols - 1 and hand == 1:
                return "0"
            if _at(group.envClasses, 0) != "align":
                return side_padding
            if hand == 1:
                return "0"
            if tag_is_present:
                return "1" if j % 2 else "0"
            return "0" if j % 2 else "1"

        for mtr in tbl:
            for j, cell in enumerate(mtr.children):
                cell.style["paddingLeft"] = f"{side_pad(j, 0)}{side_pad_unit}"
                cell.style["paddingRight"] = f"{side_pad(j, 1)}{side_pad_unit}"
    if len(group.envClasses) == 0:
        # Set zero padding on the sides of the matrix
        for mtr in tbl:
            mtr.children[0].style["paddingLeft"] = "0em"
            if len(mtr.children) == len(tbl[0].children):
                mtr.children[-1].style["paddingRight"] = "0em"

    if len(group.envClasses) > 0:
        # Justification
        align = "align" in group.envClasses or "alignat" in group.envClasses
        for row in tbl:
            if align:
                for j, cell in enumerate(row.children):
                    # Chromium does not recognize text-align: left, so use -webkit-.
                    cell.classes = ["tml-" + ("left" if j % 2 else "right")]
                if tag_is_present:
                    k = 0 if group.leqno else len(row.children) - 1
                    row.children[k].classes = []  # The default is center.
            if len(row.children) > 1 and "cases" in group.envClasses:
                row.children[1].style["paddingLeft"] = "1em"

            if "cases" in group.envClasses or "subarray" in group.envClasses:
                for cell in row.children:
                    cell.classes.append("tml-left")

    table = mathml_tree.MathNode("mtable", tbl)
    if len(group.envClasses) > 0:
        # Top and bottom padding
        if "jot" in group.envClasses:
            table.classes.append("tml-jot")
        elif "small" in group.envClasses:
            table.classes.append("tml-small")
    if group.scriptLevel == "display":
        table.set_attribute("displaystyle", "true")

    if group.autoTag or "multline" in group.envClasses:
        table.style["width"] = "100%"

    # Column separator lines and column alignment
    if group.cols and len(group.cols) > 0:
        cols = group.cols
        prev_type_was_align = False
        i_start = 0
        i_end = len(cols)

        while cols[i_start].type == "separator":
            i_start += 1
        while cols[i_end - 1].type == "separator":
            i_end -= 1

        if cols[0].type == "separator":
            if cols[1].type == "separator":
                sep = "0.15em double"
            elif cols[0].separator == "|":
                sep = "0.06em solid "
            else:
                sep = "0.06em dashed "
            for row in table.children:
                row.children[0].style["borderLeft"] = sep
        i_col = 0 if tag_is_present else -1
        for i in range(i_start, i_end):
            if cols[i].type == "align":
                col_align = TABLES.alignMap[cols[i].align]
                i_col += 1
                for row in table.children:
                    if col_align.strip() != "center" and i_col < len(row.children):
                        row.children[i_col].classes = ["tml-" + col_align.strip()]
                prev_type_was_align = True
            elif cols[i].type == "separator":
                # MathML accepts only single lines between cells, so only the first of
                # consecutive separators is read.
                if prev_type_was_align:
                    if cols[i + 1].type == "separator":
                        sep = "0.15em double"
                    elif cols[i].separator == "|":
                        sep = "0.06em solid"
                    else:
                        sep = "0.06em dashed"
                    for row in table.children:
                        if i_col < len(row.children):
                            row.children[i_col].style["borderRight"] = sep
                prev_type_was_align = False
        if cols[-1].type == "separator":
            if cols[-2].type == "separator":
                sep = "0.15em double"
            elif cols[-1].separator == "|":
                sep = "0.06em solid"
            else:
                sep = "0.06em dashed"
            for row in table.children:
                row.children[-1].style["borderRight"] = sep
                row.children[-1].style["paddingRight"] = "0.4em"

    if "small" in group.envClasses:
        # A small array. Wrap in scriptstyle.
        table = mathml_tree.MathNode("mstyle", [table])
        table.set_attribute("scriptlevel", "1")

    return table


def _aligned_handler(context: Any, args: list, opt_args: list) -> Any:
    """align, align*, aligned, alignat, alignat*, alignedat and split."""
    if "ed" not in context.envName:
        _validate_ams_environment_context(context)
    is_split = context.envName == "split"
    cols: list = []
    res = _parse_array(
        context.parser,
        {
            "cols": cols,
            "emptySingleRow": True,
            "autoTag": None if is_split else _get_auto_tag(context.envName),
            "envClasses": ["abut", "jot"],  # set row spacing and provisional column spacing
            "maxNumCols": 2 if context.envName == "split" else None,
            "leqno": context.parser.settings.leqno,
        },
        "display",
    )

    # The number of columns is the first argument where there is one, and each row must not
    # exceed it; otherwise it is the greatest number of cells in a row ("aligned" mode).
    num_maths = None
    num_cols = 0
    is_aligned_at = "at" in context.envName
    if args and args[0] and is_aligned_at:
        # The alignat environment takes an argument with the number of columns.
        arg0 = ""
        for item in args[0].body:
            arg0 += assert_node_type(item, "textord").text
        if js_is_nan(arg0):
            raise ParseError("The alignat enviroment requires a numeric first argument.")
        num_maths = js_number(arg0)
        num_cols = int(num_maths * 2)
    for row in res.body:
        if is_aligned_at:
            cur_maths = len(row) / 2
            if num_maths is not None and num_maths < cur_maths:
                raise ParseError(
                    "Too many math in a row: " + f"expected {num_to_str(num_maths)}, but got {num_to_str(cur_maths)}",
                    row[0],
                )
        elif num_cols < len(row):
            num_cols = len(row)

    # In aligned mode one \qquad goes between columns; otherwise nothing does.
    for i in range(num_cols):
        cols.append(Node(type="align", align="l" if i % 2 == 1 else "r"))
    if context.envName == "split":
        pass  # Append no more classes
    elif is_aligned_at:
        res.envClasses.append("alignat")  # Sets justification
    else:
        res.envClasses[0] = "align"  # Sets column spacing and justification
    return res


def _array_handler(context: Any, args: list, opt_args: list) -> Any:
    # No argument types are specified, so either the argument is wrapped in {} or [], and the
    # parser returns an "ordgroup" wrapping some symbol node, or it is a bare symbol node.
    sym_node = check_symbol_node_type(args[0])
    colalign = [args[0]] if sym_node else assert_node_type(args[0], "ordgroup").body
    cols = []
    for nde in colalign:
        ca = assert_symbol_node_type(nde).text
        if ca in ("l", "c", "r"):
            cols.append(Node(type="align", align=ca))
        elif ca == "|":
            cols.append(Node(type="separator", separator="|"))
        elif ca == ":":
            cols.append(Node(type="separator", separator=":"))
        else:
            raise ParseError("Unknown column alignment: " + ca, nde)
    arraystretch, arraycolsep = _array_gaps(context.parser.gullet.macros)
    res = {
        "cols": cols,
        "envClasses": ["array"],
        "maxNumCols": len(cols),
        "arraystretch": arraystretch,
        "arraycolsep": arraycolsep,
    }
    return _parse_array(context.parser, res, _d_cell_style(context.envName))


# Arrays are part of LaTeX, defined in lttab.dtx. {darray} is an {array} environment whose cells
# are set in \displaystyle, as defined in nccmath.sty.
define_environment(["array", "darray"], {"numArgs": 1}, _array_handler, _mathml_builder, "array")


_MATRIX_DELIMITERS = {
    "matrix": None,
    "pmatrix": ["(", ")"],
    "bmatrix": ["[", "]"],
    "Bmatrix": ["\\{", "\\}"],
    "vmatrix": ["|", "|"],
    "Vmatrix": ["\\Vert", "\\Vert"],
}


def _matrix_handler(context: Any, args: list, opt_args: list) -> Any:
    delimiters = _MATRIX_DELIMITERS[context.envName.replace("*", "", 1)]
    col_align = "c"
    payload: dict[str, Any] = {"envClasses": [], "cols": []}
    if context.envName[-1:] == "*":
        # One of the mathtools starred functions. Parse the optional alignment argument.
        parser = context.parser
        parser.consume_spaces()
        if parser.fetch().text == "[":
            parser.consume()
            parser.consume_spaces()
            col_align = parser.fetch().text
            if col_align not in ("l", "c", "r"):
                raise ParseError("Expected l or c or r", parser.next_token)
            parser.consume()
            parser.consume_spaces()
            parser.expect("]")
            parser.consume()
            payload["cols"] = []
    res = _parse_array(context.parser, payload, "text")
    shared_col = Node(type="align", align=col_align)
    res.cols = [shared_col] * len(res.body[0]) if len(res.body) > 0 else []
    arraystretch, arraycolsep = _array_gaps(context.parser.gullet.macros)
    res.arraystretch = arraystretch
    if arraycolsep:
        res.arraycolsep = arraycolsep
    if delimiters:
        return Node(
            type="leftright",
            mode=context.mode,
            body=[res],
            left=delimiters[0],
            right=delimiters[1],
            rightColor=None,  # \right is uninfluenced by \color in an array
        )
    return res


# The matrix environments of amsmath build on LaTeX's array environment. The mathtools package
# adds starred versions, which take an optional left|center|right justification argument.
define_environment(
    [
        "matrix",
        "pmatrix",
        "bmatrix",
        "Bmatrix",
        "vmatrix",
        "Vmatrix",
        "matrix*",
        "pmatrix*",
        "bmatrix*",
        "Bmatrix*",
        "vmatrix*",
        "Vmatrix*",
    ],
    {"numArgs": 0},
    _matrix_handler,
    _mathml_builder,
    "array",
)


def _bordermatrix_handler(context: Any, args: list, opt_args: list) -> Any:
    payload: dict[str, Any] = {"cols": [], "envClasses": ["bordermatrix"]}
    res = _parse_array(context.parser, payload, "text")
    shared_col = Node(type="align", align="c")
    res.cols = [shared_col] * len(res.body[0]) if len(res.body) > 0 else []
    res.envClasses = []
    res.arraystretch = 1
    if context.envName == "matrix":
        return res
    return bordermatrix_parse_tree(res, context.delimiters)


define_environment(["bordermatrix"], {"numArgs": 0}, _bordermatrix_handler, _mathml_builder, "array")


def _smallmatrix_handler(context: Any, args: list, opt_args: list) -> Any:
    return _parse_array(context.parser, {"envClasses": ["small"]}, "script")


define_environment(["smallmatrix"], {"numArgs": 0}, _smallmatrix_handler, _mathml_builder, "array")


def _subarray_handler(context: Any, args: list, opt_args: list) -> Any:
    # Parsing of {subarray} is similar to {array}
    sym_node = check_symbol_node_type(args[0])
    colalign = [args[0]] if sym_node else assert_node_type(args[0], "ordgroup").body
    cols = []
    for nde in colalign:
        ca = assert_symbol_node_type(nde).text
        # {subarray} recognizes only "l" and "c"
        if ca in ("l", "c"):
            cols.append(Node(type="align", align=ca))
        else:
            raise ParseError("Unknown column alignment: " + ca, nde)
    if len(cols) > 1:
        raise ParseError("{subarray} can contain only one column")
    res = _parse_array(context.parser, {"cols": cols, "envClasses": ["small"]}, "script")
    if len(res.body) > 0 and len(res.body[0]) > 1:
        raise ParseError("{subarray} can contain only one column")
    return res


define_environment(["subarray"], {"numArgs": 1}, _subarray_handler, _mathml_builder, "array")


def _cases_handler(context: Any, args: list, opt_args: list) -> Any:
    payload: dict[str, Any] = {"cols": [], "envClasses": ["cases"]}
    res = _parse_array(context.parser, payload, _d_cell_style(context.envName))
    return Node(
        type="leftright",
        mode=context.mode,
        body=[res],
        left="." if "r" in context.envName else "\\{",
        right="\\}" if "r" in context.envName else ".",
        rightColor=None,
    )


# A cases environment (in amsmath.sty) is almost equivalent to
# \left\{\begin{array}{@{}l@{\quad}l@{}} … \end{array}\right.
# {dcases} is a {cases} environment whose cells are set in \displaystyle, as defined in
# mathtools.sty. {rcases} is another mathtools environment, with the brace on the right.
define_environment(["cases", "dcases", "rcases", "drcases"], {"numArgs": 0}, _cases_handler, _mathml_builder, "array")


# In the align environment, ampersands specify the number of columns in each row and locate the
# spacing between columns. align gets automatic numbering; align* and aligned do not. The
# alignedat environment can be used in math mode.
define_environment(["align", "align*", "aligned", "split"], {"numArgs": 0}, _aligned_handler, _mathml_builder, "array")

# alignat is like align, but the maximum number of columns in each row must be given explicitly.
define_environment(["alignat", "alignat*", "alignedat"], {"numArgs": 1}, _aligned_handler, _mathml_builder, "array")


def _gathered_handler(context: Any, args: list, opt_args: list) -> Any:
    if context.envName != "gathered":
        _validate_ams_environment_context(context)
    res = {
        "cols": [],
        "envClasses": ["abut", "jot"],
        "autoTag": _get_auto_tag(context.envName),
        "emptySingleRow": True,
        "leqno": context.parser.settings.leqno,
    }
    return _parse_array(context.parser, res, "display")


# A gathered environment is like an array environment with one centered column, but its rows are
# lines, so they get \jot line spacing and their contents are set in \displaystyle.
define_environment(["gathered", "gather", "gather*"], {"numArgs": 0}, _gathered_handler, _mathml_builder, "array")


def _equation_handler(context: Any, args: list, opt_args: list) -> Any:
    _validate_ams_environment_context(context)
    res = {
        "autoTag": _get_auto_tag(context.envName),
        "emptySingleRow": True,
        "singleRow": True,
        "maxNumCols": 1,
        "envClasses": ["align"],
        "leqno": context.parser.settings.leqno,
    }
    return _parse_array(context.parser, res, "display")


define_environment(["equation", "equation*"], {"numArgs": 0}, _equation_handler, _mathml_builder, "array")


def _multline_handler(context: Any, args: list, opt_args: list) -> Any:
    _validate_ams_environment_context(context)
    res = {
        "autoTag": context.envName == "multline",
        "maxNumCols": 1,
        "envClasses": ["jot", "multline"],
        "leqno": context.parser.settings.leqno,
    }
    return _parse_array(context.parser, res, "display")


define_environment(["multline", "multline*"], {"numArgs": 0}, _multline_handler, _mathml_builder, "array")


def _cd_handler(context: Any, args: list, opt_args: list) -> Any:
    _validate_ams_environment_context(context)
    return parse_cd(context.parser)


define_environment(["CD"], {"numArgs": 0}, _cd_handler, _mathml_builder, "array")


def _hline_handler(context: Any, args: list, opt_args: list) -> Any:
    raise ParseError(f"{context.funcName} valid only within array environment")


# Catch \hline outside an array environment. The node type is never used.
define_function(
    ["\\hline", "\\hdashline"],
    {"numArgs": 0, "allowedInText": True, "allowedInMath": True},
    _hline_handler,
    None,
    "text",
)
