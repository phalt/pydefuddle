"""Port of upstream temml's ``src/functions/delimiter.js``."""

from typing import Any

from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree
from pydefuddle.temml._nodes import Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_function
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.parse_node import assert_node_type, check_symbol_node_type
from pydefuddle.temml.symbols import symbols
from pydefuddle.temml.utils import js_string, js_truthy, num_to_str


def is_delimiter(text: str) -> bool:
    return len(text) > 0 and (text in TABLES.delimiters or text in TABLES.delimiterSizes or text in TABLES.dels)


def _check_delimiter(delim: Any, context: Any) -> Any:
    if delim.type == "ordgroup" and len(delim.body) == 1:
        delim = delim.body[0]  # Unwrap the braces
    sym_delim = check_symbol_node_type(delim)
    if sym_delim and sym_delim.text in TABLES.delimiters:
        # A character that is not in the MathML operator dictionary will not stretch, so
        # replace such characters with ones that will.
        if sym_delim.text in ("<", "\\lt"):
            sym_delim.text = "⟨"
        if sym_delim.text in (">", "\\gt"):
            sym_delim.text = "⟩"
        return sym_delim
    if sym_delim:
        raise ParseError(
            f"Invalid delimiter '{js_string(sym_delim.text)}' after '{js_string(context.funcName)}'", delim
        )
    raise ParseError(f"Invalid delimiter type '{js_string(delim.type)}'", delim)


def _make_fence_mo(delim: str, mode: str, form: str, is_stretchy: bool) -> mathml_tree.MathNode:
    text = "" if delim == "." else delim
    node = mathml_tree.MathNode("mo", [mml.make_text(text, mode)])
    node.set_attribute("fence", "true")
    node.set_attribute("form", form)
    node.set_attribute("stretchy", "true" if is_stretchy else "false")
    return node


def _delimsizing_handler(context: Any, args: list, opt_args: list) -> Node:
    delim = _check_delimiter(args[0], context)
    sizes = TABLES.delimiterSizes[context.funcName]

    delim_node = Node(
        type="delimsizing",
        mode=context.parser.mode,
        size=sizes["size"],
        mclass=sizes["mclass"],
        delim=delim.text,
    )
    next_token = context.parser.fetch().text
    if next_token != "^" and next_token != "_":
        return delim_node
    # Chromium mis-renders a sized delim that is the base of a supsub, so wrap it in an ordgroup.
    return Node(type="ordgroup", mode="math", body=[delim_node, Node(type="ordgroup", mode="math", body=[])])


def _delimsizing_builder(group: Any, style: Any = None) -> Any:
    delim = "" if group.delim == "." else group.delim

    node = mathml_tree.MathNode("mo", [mml.make_text(delim, group.mode)])

    if group.mclass in ("mopen", "mclose"):
        # Only some of the delimsizing functions act as fences.
        node.set_attribute("fence", "true")
    else:
        # Explicitly disable fencing if it's not a fence, to override the defaults.
        node.set_attribute("fence", "false")
    if delim in TABLES.needExplicitStretch or "arrow" in delim:
        node.set_attribute("stretchy", "true")
    node.set_attribute("symmetric", "true")  # Needed for tall arrows in Firefox.
    node.set_attribute("minsize", num_to_str(TABLES.sizeToMaxHeight[group.size]) + "em")
    node.set_attribute("maxsize", num_to_str(TABLES.sizeToMaxHeight[group.size]) + "em")
    return node


define_function(
    [
        "\\bigl",
        "\\Bigl",
        "\\biggl",
        "\\Biggl",
        "\\bigr",
        "\\Bigr",
        "\\biggr",
        "\\Biggr",
        "\\bigm",
        "\\Bigm",
        "\\biggm",
        "\\Biggm",
        "\\big",
        "\\Big",
        "\\bigg",
        "\\Bigg",
    ],
    {"numArgs": 1, "argTypes": ["primitive"]},
    _delimsizing_handler,
    _delimsizing_builder,
    "delimsizing",
)


def _assert_parsed(group: Any) -> None:
    if not js_truthy(group.body):
        raise AssertionError("Bug: The delim ParseNode wasn't fully parsed.")


def _right_handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(type="leftright-right", mode=context.parser.mode, delim=_check_delimiter(args[0], context).text)


define_function(["\\right"], {"numArgs": 1, "argTypes": ["primitive"]}, _right_handler, None, "leftright-right")


def _left_handler(context: Any, args: list, opt_args: list) -> Node:
    delim = _check_delimiter(args[0], context)

    parser = context.parser
    parser.leftright_depth += 1
    body = parser.parse_expression(False, "\\right", True)
    next_token = parser.fetch()
    while next_token.text == "\\middle":
        parser.consume()
        middle = parser.fetch().text
        if not symbols()["math"].get(middle):
            raise ParseError(f"Invalid delimiter '{middle}' after '\\middle'")
        _check_delimiter(Node(type="atom", mode="math", text=middle), Node(funcName="\\middle"))
        body.append(Node(type="middle", mode="math", delim=middle))
        parser.consume()
        body = body + parser.parse_expression(False, "\\right", True)
        next_token = parser.fetch()
    parser.leftright_depth -= 1
    parser.expect("\\right", False)
    right = assert_node_type(parser.parse_function(), "leftright-right")
    return Node(
        type="leftright",
        mode=parser.mode,
        body=body,
        left=delim.text,
        right=right.delim,
        isStretchy=True,
    )


def _leftright_builder(group: Any, style: Any) -> Any:
    _assert_parsed(group)
    inner = mml.build_expression(group.body, style)

    inner.insert(0, _make_fence_mo(group.left, group.mode, "prefix", True))

    right_node = _make_fence_mo(group.right, group.mode, "postfix", True)
    if len(group.body) > 0:
        last_element = group.body[-1]
        if last_element.type == "color" and not last_element.isTextColor:
            right_node.set_attribute("mathcolor", last_element.color)
    inner.append(right_node)

    return mml.make_row(inner)


define_function(["\\left"], {"numArgs": 1, "argTypes": ["primitive"]}, _left_handler, _leftright_builder, "leftright")


def _delimiter_handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    func_name = context.funcName
    if parser.mode == "text":
        return Node(type="textord", mode="text", text=func_name, loc=context.token.loc)
    if not parser.settings.wrap_delimiter_pairs:
        # Treat this token as an ordinary symbol.
        return Node(type="atom", mode="math", family="open", loc=context.token.loc, text=func_name)
    # Otherwise, try to wrap a pair of delimiters with an <mrow>.
    right_delim = TABLES.leftToRight[func_name]
    # Parse the inner expression, looking for the corresponding right delimiter.
    body = parser.parse_expression(False, right_delim, False)
    next_token = parser.fetch().text

    if next_token != right_delim:
        # There is no matching right delimiter. Throw control back to the renderer, which
        # reparses the whole expression with wrap_delimiter_pairs set to false.
        raise ParseError("Unmatched delimiter")
    parser.consume()

    return Node(type="delimiter", mode=parser.mode, body=body, left=func_name, right=right_delim)


def _delimiter_builder(group: Any, style: Any) -> Any:
    _assert_parsed(group)
    inner = mml.build_expression(group.body, style)

    inner.insert(0, _make_fence_mo(group.left, group.mode, "prefix", False))

    right_node = _make_fence_mo(group.right, group.mode, "postfix", False)
    if len(group.body) > 0:
        last_element = group.body[-1]
        if last_element.type == "color" and not last_element.isTextColor:
            right_node.set_attribute("mathcolor", last_element.color)
    inner.append(right_node)

    return mml.make_row(inner)


def _define_delimiters() -> None:
    define_function(
        list(TABLES.leftDelimiterNames),
        {"numArgs": 0, "allowedInText": True, "allowedInMath": True, "allowedInArgument": True},
        _delimiter_handler,
        _delimiter_builder,
        "delimiter",
    )


_define_delimiters()


def _middle_handler(context: Any, args: list, opt_args: list) -> Node:
    delim = _check_delimiter(args[0], context)
    if not context.parser.leftright_depth:
        raise ParseError("\\middle without preceding \\left", delim)

    return Node(type="middle", mode=context.parser.mode, delim=delim.text)


def _middle_builder(group: Any, style: Any = None) -> Any:
    text_node = mml.make_text(group.delim, group.mode)
    middle_node = mathml_tree.MathNode("mo", [text_node])
    middle_node.set_attribute("stretchy", "true")
    middle_node.set_attribute("form", "infix")
    if text_node.text != "/":
        # MathML gives 5/18em spacing to each <mo> element; \middle should get delimiter spacing.
        middle_node.set_attribute("lspace", "0.05em")
        middle_node.set_attribute("rspace", "0.05em")
    return middle_node


define_function(["\\middle"], {"numArgs": 1, "argTypes": ["primitive"]}, _middle_handler, _middle_builder, "middle")
