"""Port of upstream temml's ``src/functions/def.js``, the TeX assignments."""

from typing import Any

from pydefuddle._js import js_re, parse_int
from pydefuddle.temml._nodes import Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import define_function
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.parse_node import assert_node_type

_CONTROL_SEQUENCE_REGEX = js_re(r"/^(?:[\\{}$&#^_]|EOF)$/")
_ARG_NUMBER_REGEX = js_re(r"/^[1-9]$/")
_DIGIT_REGEX = js_re(r"/^[0-9]$/")


def _check_control_sequence(tok: Any) -> str:
    name = tok.text
    if _CONTROL_SEQUENCE_REGEX.test(name):
        raise ParseError("Expected a control sequence", tok)
    return name


def _get_rhs(parser: Any) -> Any:
    tok = parser.gullet.pop_token()
    if tok.text == "=":
        # consume optional equals
        tok = parser.gullet.pop_token()
        if tok.text == " ":
            # consume one optional space
            tok = parser.gullet.pop_token()
    return tok


def _let_command(parser: Any, name: str, tok: Any, is_global: bool) -> None:
    macro = parser.gullet.macros.get(tok.text)
    if macro is None:
        # Don't expand it later even if a macro with the same name is defined, as in
        # \let\foo=\frac \def\frac{\relax} \frac12
        tok.noexpand = True
        macro = Node(
            tokens=[tok],
            numArgs=0,
            # reproduce the same behavior in expansion
            unexpandable=not parser.gullet.is_expandable(tok.text),
        )
    parser.gullet.macros.set(name, macro, is_global)


def _prefix_handler(context: Any, args: list, opt_args: list) -> Any:
    parser = context.parser
    parser.consume_spaces()
    token = parser.fetch()
    if TABLES.globalMap.get(token.text):
        # Temml has no \par, so \long is ignored.
        if context.funcName in ("\\global", "\\\\globallong"):
            token.text = TABLES.globalMap[token.text]
        return assert_node_type(parser.parse_function(), "internal")
    raise ParseError("Invalid token after macro prefix", token)


define_function(
    ["\\global", "\\long", "\\\\globallong"],  # the last can't be entered directly
    {"numArgs": 0, "allowedInText": True},
    _prefix_handler,
    None,
    "internal",
)


def _def_handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    func_name = context.funcName
    tok = parser.gullet.pop_token()
    name = tok.text
    if _CONTROL_SEQUENCE_REGEX.test(name):
        raise ParseError("Expected a control sequence", tok)

    num_args = 0
    insert = None
    delimiters: list[list[str]] = [[]]
    # <parameter text> contains no braces
    while parser.gullet.future().text != "{":
        tok = parser.gullet.pop_token()
        if tok.text == "#":
            # If the very last character of the <parameter text> is #, so that this # is
            # immediately followed by {, TeX behaves as if the { had been inserted at the right
            # end of both the parameter text and the replacement text.
            if parser.gullet.future().text == "{":
                insert = parser.gullet.future()
                delimiters[num_args].append("{")
                break

            # The first appearance of # must be followed by 1, the next by 2 and so on, up to
            # the nine arguments TeX allows.
            tok = parser.gullet.pop_token()
            if not _ARG_NUMBER_REGEX.test(tok.text):
                raise ParseError(f'Invalid argument number "{tok.text}"')
            if parse_int(tok.text) != num_args + 1:
                raise ParseError(f'Argument number "{tok.text}" out of order')
            num_args += 1
            delimiters.append([])
        elif tok.text == "EOF":
            raise ParseError("Expected a macro definition")
        else:
            delimiters[num_args].append(tok.text)
    # replacement text, enclosed in '{' and '}' and properly nested
    tokens = parser.gullet.consume_arg()[0]
    if insert:
        tokens.insert(0, insert)

    if func_name in ("\\edef", "\\xdef"):
        tokens = parser.gullet.expand_tokens(tokens)
        if len(tokens) > parser.gullet.settings.max_expand:
            raise ParseError("Too many expansions in an " + func_name)
        tokens.reverse()  # to fit in with stack order
    # The final argument is the expansion of the macro.
    parser.gullet.macros.set(
        name,
        Node(tokens=tokens, numArgs=num_args, delimiters=delimiters),
        func_name == TABLES.globalMap.get(func_name),
    )
    return Node(type="internal", mode=parser.mode)


define_function(
    ["\\def", "\\gdef", "\\edef", "\\xdef"],
    {"numArgs": 0, "allowedInText": True, "primitive": True},
    _def_handler,
    None,
    "internal",
)


def _let_handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    name = _check_control_sequence(parser.gullet.pop_token())
    parser.gullet.consume_spaces()
    tok = _get_rhs(parser)
    _let_command(parser, name, tok, context.funcName == "\\\\globallet")
    return Node(type="internal", mode=parser.mode)


define_function(
    ["\\let", "\\\\globallet"],  # the last can't be entered directly
    {"numArgs": 0, "allowedInText": True, "primitive": True},
    _let_handler,
    None,
    "internal",
)


def _futurelet_handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    name = _check_control_sequence(parser.gullet.pop_token())
    middle = parser.gullet.pop_token()
    tok = parser.gullet.pop_token()
    _let_command(parser, name, tok, context.funcName == "\\\\globalfuture")
    parser.gullet.push_token(tok)
    parser.gullet.push_token(middle)
    return Node(type="internal", mode=parser.mode)


define_function(
    ["\\futurelet", "\\\\globalfuture"],  # the last can't be entered directly
    {"numArgs": 0, "allowedInText": True, "primitive": True},
    _futurelet_handler,
    None,
    "internal",
)


def _newcommand_handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    func_name = context.funcName
    tok = parser.gullet.pop_token()
    if tok.text == "{":
        name = _check_control_sequence(parser.gullet.pop_token())
        parser.gullet.pop_token()
    else:
        name = _check_control_sequence(tok)

    exists = parser.gullet.is_defined(name)
    if exists and func_name == "\\newcommand":
        raise ParseError(f"\\newcommand{{{name}}} attempting to redefine {name}; use \\renewcommand")
    if not exists and func_name == "\\renewcommand":
        raise ParseError(f"\\renewcommand{{{name}}} when command {name} does not yet exist; use \\newcommand")

    num_args = 0
    if parser.gullet.future().text == "[":
        parser.gullet.pop_token()
        tok = parser.gullet.pop_token()
        if not _DIGIT_REGEX.test(tok.text):
            raise ParseError(f'Invalid number of arguments: "{tok.text}"')
        num_args = parse_int(tok.text)
        tok = parser.gullet.pop_token()
        if tok.text != "]":
            raise ParseError(f'Invalid argument "{tok.text}"')

    # replacement text, enclosed in '{' and '}' and properly nested
    tokens = parser.gullet.consume_arg()[0]

    if not (func_name == "\\providecommand" and parser.gullet.macros.has(name)):
        # \providecommand is ignored when the macro exists.
        parser.gullet.macros.set(name, Node(tokens=tokens, numArgs=num_args))

    return Node(type="internal", mode=parser.mode)


define_function(
    ["\\newcommand", "\\renewcommand", "\\providecommand"],
    {"numArgs": 0, "allowedInText": True, "primitive": True},
    _newcommand_handler,
    None,
    "internal",
)
