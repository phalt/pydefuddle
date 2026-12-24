"""Port of upstream temml's ``src/environments/borderTree.js``, a helper for ``\\bordermatrix``."""

from typing import Any

from pydefuddle.temml._nodes import Node


def _filled(length: int, value: Any) -> list:
    """``new Array(length).fill(value)``, which upstream lets throw for a negative length."""
    if length < 0:
        raise ValueError("Invalid array length")
    return [value] * length


def _rows(length: int) -> list[list]:
    """``new Array(length).fill().map(() => [])``."""
    return [[] for _ in _filled(length, None)]


def _ord_group(body: list) -> Node:
    return Node(type="ordgroup", mode="math", body=body, semisimple=True)


def _phantom(body: Any, node_type: str) -> Node:
    return Node(type=node_type, mode="math", body=_ord_group(body))


def bordermatrix_parse_tree(matrix: Any, delimiters: Any) -> Node:
    """Rearrange a {matrix} parse tree into one that renders as TeX's \\bordermatrix.

    The result holds a {pmatrix} as the bottom half of a <mover>, whose top holds the
    \\bordermatrix headings and \\hphantom copies of the {pmatrix} contents, so that the column
    widths match top and bottom. The left {matrix} has one column of the elements shifted out of
    the matrix, plus \\vphantom copies, so that the row heights match as well.
    """
    body = matrix.body
    body[0].pop(0)  # dispose of top left cell

    # An array for the left column
    left_column_body: list[list] = _rows(len(body) - 1)
    for i in range(1, len(body)):
        # The visible part of the cell
        left_column_body[i - 1].append(body[i].pop(0))
        # A vphantom with contents from the pmatrix, to set the minimum cell height
        phantom_body = list(body[i])
        left_column_body[i - 1].append(_phantom(phantom_body, "vphantom"))

    # An array for the top row
    top_row_body: list[list] = _rows(len(body))
    for cell in body[0]:
        top_row_body[0].append(cell)
    # Copy the rest of the pmatrix, squashed via \hphantom
    for i in range(1, len(body)):
        for j in range(len(body[0])):
            top_row_body[i].append(_phantom(body[i][j].body, "hphantom"))

    # Squash the top row of the main {pmatrix}
    for j in range(len(body[0])):
        body[0][j] = _phantom(body[0][j].body, "hphantom")

    # Now wrap the arrays in the proper parse nodes.

    left_column = Node(
        type="array",
        mode="math",
        body=left_column_body,
        cols=[Node(type="align", align="c")],
        rowGaps=_filled(len(left_column_body) - 1, None),
        hLinesBeforeRow=_rows(len(left_column_body) + 1),
        envClasses=[],
        scriptLevel="text",
        arraystretch=1,
        labels=_filled(len(left_column_body), ""),
        arraycolsep=Node(number=0.04, unit="em"),
    )

    shared_col = Node(type="align", align="c")
    top_row = Node(
        type="array",
        mode="math",
        body=top_row_body,
        cols=_filled(len(top_row_body), shared_col),
        rowGaps=_filled(len(top_row_body) - 1, None),
        hLinesBeforeRow=_rows(len(top_row_body) + 1),
        envClasses=[],
        scriptLevel="text",
        arraystretch=1,
        labels=_filled(len(top_row_body), ""),
        arraycolsep=None,
    )

    top_wrapper = Node(
        type="styling",
        mode="math",
        scriptLevel="text",  # Must be set explicitly; the default level is "script".
        body=[top_row],
    )

    container = Node(
        type="leftright",
        mode="math",
        body=[matrix],
        left=delimiters[0] if delimiters else "(",
        right=delimiters[1] if delimiters else ")",
        rightColor=None,
    )

    base = Node(
        type="op",  # The base of a TeX \overset
        mode="math",
        limits=True,
        alwaysHandleSupSub=True,
        parentIsSupSub=True,
        symbol=False,
        suppressBaseShift=True,
        body=[container],
    )

    mover = Node(
        type="supsub",  # the MathML equivalent of TeX's \overset
        mode="math",
        stack=True,
        base=base,  # keeps the {pmatrix} aligned with the math centerline
        sup=top_wrapper,
        sub=None,
    )

    return _ord_group([left_column, mover])
