"""Port of upstream temml's ``src/functions/op.js``, the large operators and math operators."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node, length
from pydefuddle.temml.define import define_function, ordargument
from pydefuddle.temml.functions.delimiter import is_delimiter
from pydefuddle.temml.utils import js_truthy

_ORD_ATOM_TYPES = ["textord", "mathord", "atom"]

# Most operators have a large successor symbol, but these don't.
_NO_SUCCESSOR = ["\\smallint"]

# Math operators such as \sin need a space between these types and themselves.
ORD_TYPES = ["textord", "mathord", "ordgroup", "close", "leftright", "font"]


def _set_spacing(node: Any) -> None:
    """The author wrote a \\mathop{…}, so use OP spacing: a thin space per TeXbook p170."""
    node.attributes["lspace"] = "0.1667em"
    node.attributes["rspace"] = "0.1667em"


def _mathml_builder(group: Any, style: Any) -> Any:
    if group.symbol:
        # This is a symbol. Just add the symbol.
        node = mathml_tree.MathNode("mo", [mml.make_text(group.name, group.mode)])
        if group.name in _NO_SUCCESSOR:
            node.set_attribute("largeop", "false")
        else:
            node.set_attribute("movablelimits", "false")
        if group.fromMathOp:
            _set_spacing(node)
    elif js_truthy(group.body):
        # This is an operator with children. Add them.
        node = mathml_tree.MathNode("mo", mml.build_expression(group.body, style))
        if group.fromMathOp:
            _set_spacing(node)
    else:
        # This is a text operator. Add all of the characters from the operator's name.
        node = mathml_tree.MathNode("mi", [mathml_tree.TextNode(group.name[1:])])

        if not group.parentIsSupSub:
            # Append an invisible <mo>&ApplyFunction;</mo>.
            operator = mathml_tree.MathNode("mo", [mml.make_text("\u2061", "text")])
            row = [node, operator]
            if group.needsLeadingSpace:
                lead = mathml_tree.MathNode("mspace")
                lead.set_attribute("width", "0.1667em")  # thin space
                row.insert(0, lead)
            if not group.isFollowedByDelimiter:
                trail = mathml_tree.MathNode("mspace")
                trail.set_attribute("width", "0.1667em")  # thin space
                row.append(trail)
            node = mathml_tree.MathNode("mrow", row)

    return node


_SINGLE_CHAR_BIG_OPS = {
    "\u220f": "\\prod",
    "\u2210": "\\coprod",
    "\u2211": "\\sum",
    "\u22c0": "\\bigwedge",
    "\u22c1": "\\bigvee",
    "\u22c2": "\\bigcap",
    "\u22c3": "\\bigcup",
    "\u2a00": "\\bigodot",
    "\u2a01": "\\bigoplus",
    "\u2a02": "\\bigotimes",
    "\u2a04": "\\biguplus",
    "\u2a05": "\\bigsqcap",
    "\u2a06": "\\bigsqcup",
    "\u2a03": "\\bigcupdot",
    "\u2a07": "\\bigdoublevee",
    "\u2a08": "\\bigdoublewedge",
    "\u2a09": "\\bigtimes",
}


def _big_op_handler(context: Any, args: list, opt_args: list) -> Node:
    f_name = context.funcName
    if len(f_name) == 1:
        f_name = _SINGLE_CHAR_BIG_OPS[f_name]
    return Node(
        type="op",
        mode=context.parser.mode,
        limits=True,
        parentIsSupSub=False,
        symbol=True,
        stack=False,  # This is true for \stackrel{}, not here.
        name=f_name,
    )


define_function(
    [
        "\\coprod",
        "\\bigvee",
        "\\bigwedge",
        "\\biguplus",
        "\\bigcupplus",
        "\\bigcupdot",
        "\\bigcap",
        "\\bigcup",
        "\\bigdoublevee",
        "\\bigdoublewedge",
        "\\intop",
        "\\prod",
        "\\sum",
        "\\bigotimes",
        "\\bigoplus",
        "\\bigodot",
        "\\bigsqcap",
        "\\bigsqcup",
        "\\bigtimes",
        "\\smallint",
        "\u220f",
        "\u2210",
        "\u2211",
        "\u22c0",
        "\u22c1",
        "\u22c2",
        "\u22c3",
        "\u2a00",
        "\u2a01",
        "\u2a02",
        "\u2a03",
        "\u2a04",
        "\u2a05",
        "\u2a06",
        "\u2a07",
        "\u2a08",
        "\u2a09",
    ],
    {"numArgs": 0},
    _big_op_handler,
    _mathml_builder,
    "op",
)


def _mathop_handler(context: Any, args: list, opt_args: list) -> Node:
    body = args[0]
    # Wrapping a <mo> around a <mi> or <mord> would be invalid MathML, so in that case promote
    # the text contents of the body to the parent.
    arr = body.body if js_truthy(body.body) else [body]
    is_symbol = length(arr) == 1 and arr[0].type in _ORD_ATOM_TYPES
    return Node(
        type="op",
        mode=context.parser.mode,
        limits=True,
        parentIsSupSub=False,
        symbol=is_symbol,
        fromMathOp=True,
        stack=False,
        name=arr[0].text if is_symbol else None,
        body=None if is_symbol else ordargument(body),
    )


define_function(["\\mathop"], {"numArgs": 1, "primitive": True}, _mathop_handler, _mathml_builder, "op")


_SINGLE_CHAR_INTEGRALS = {
    "\u222b": "\\int",
    "\u222c": "\\iint",
    "\u222d": "\\iiint",
    "\u222e": "\\oint",
    "\u222f": "\\oiint",
    "\u2230": "\\oiiint",
    "\u2231": "\\intclockwise",
    "\u2232": "\\varointclockwise",
    "\u2a0c": "\\iiiint",
    "\u2a0d": "\\intbar",
    "\u2a0e": "\\intBar",
    "\u2a0f": "\\fint",
    "\u2a12": "\\rppolint",
    "\u2a13": "\\scpolint",
    "\u2a15": "\\pointint",
    "\u2a16": "\\sqint",
    "\u2a17": "\\intlarhk",
    "\u2a18": "\\intx",
    "\u2a19": "\\intcap",
    "\u2a1a": "\\intcup",
}


def _text_op_handler(limits: bool):
    def handler(context: Any, args: list, opt_args: list) -> Node:
        parser = context.parser
        prev_atom_type = parser.prev_atom_type
        nxt = parser.gullet.future().text
        return Node(
            type="op",
            mode=parser.mode,
            limits=limits,
            parentIsSupSub=False,
            symbol=False,
            stack=False,
            isFollowedByDelimiter=is_delimiter(nxt),
            needsLeadingSpace=len(prev_atom_type) > 0 and prev_atom_type in ORD_TYPES,
            name=context.funcName,
        )

    return handler


# No limits, not symbols
define_function(
    [
        "\\arcsin",
        "\\arccos",
        "\\arctan",
        "\\arctg",
        "\\arcctg",
        "\\arg",
        "\\ch",
        "\\cos",
        "\\cosec",
        "\\cosh",
        "\\cot",
        "\\cotg",
        "\\coth",
        "\\csc",
        "\\ctg",
        "\\cth",
        "\\deg",
        "\\dim",
        "\\exp",
        "\\hom",
        "\\ker",
        "\\lg",
        "\\ln",
        "\\log",
        "\\sec",
        "\\sin",
        "\\sinh",
        "\\sh",
        "\\sgn",
        "\\tan",
        "\\tanh",
        "\\tg",
        "\\th",
    ],
    {"numArgs": 0},
    _text_op_handler(False),
    _mathml_builder,
    "op",
)

# Limits, not symbols
define_function(
    ["\\det", "\\gcd", "\\inf", "\\lim", "\\max", "\\min", "\\Pr", "\\sup"],
    {"numArgs": 0},
    _text_op_handler(True),
    _mathml_builder,
    "op",
)


def _integral_handler(context: Any, args: list, opt_args: list) -> Node:
    f_name = context.funcName
    if len(f_name) == 1:
        f_name = _SINGLE_CHAR_INTEGRALS[f_name]
    return Node(
        type="op",
        mode=context.parser.mode,
        limits=False,
        parentIsSupSub=False,
        symbol=True,
        stack=False,
        name=f_name,
    )


# No limits, symbols
define_function(
    [
        "\\int",
        "\\iint",
        "\\iiint",
        "\\iiiint",
        "\\oint",
        "\\oiint",
        "\\oiiint",
        "\\intclockwise",
        "\\varointclockwise",
        "\\intbar",
        "\\intBar",
        "\\fint",
        "\\rppolint",
        "\\scpolint",
        "\\pointint",
        "\\sqint",
        "\\intlarhk",
        "\\intx",
        "\\intcap",
        "\\intcup",
        "\u222b",
        "\u222c",
        "\u222d",
        "\u222e",
        "\u222f",
        "\u2230",
        "\u2231",
        "\u2232",
        "\u2a0c",
        "\u2a0d",
        "\u2a0e",
        "\u2a0f",
        "\u2a12",
        "\u2a13",
        "\u2a15",
        "\u2a16",
        "\u2a17",
        "\u2a18",
        "\u2a19",
        "\u2a1a",
    ],
    {"numArgs": 0, "allowedInArgument": True},
    _integral_handler,
    _mathml_builder,
    "op",
)
