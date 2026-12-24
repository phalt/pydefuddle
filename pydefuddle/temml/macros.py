"""Port of upstream temml's ``src/macros.js``. The macros that are plain strings are in
``temml_tables.json``; the ones that are JavaScript functions are ported here."""

import math
from typing import Any

from pydefuddle._js import js_re, trim
from pydefuddle.temml._nodes import Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import MACROS, define_macro
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.symbols import symbols
from pydefuddle.temml.utils import num_to_str


def builtin_macros() -> dict[str, Any]:
    """The built-in macros: the dumped strings plus the ported functions."""
    return {**TABLES.macros, **MACROS}


def string_from_arg(arg: list) -> str:
    """The argument's tokens, which are in reverse order, as a string."""
    return "".join(token.text for token in reversed(arg))


def _recreate_arg_str(context: Any) -> str:
    """The macro's original argument string, rebuilt from its parse tokens."""
    tokens = context.consume_args(1)[0]
    out = ""
    expected_loc = tokens[-1].loc.start
    for token in reversed(tokens):
        actual_loc = token.loc.start
        if actual_loc > expected_loc:
            # context.consume_args has eaten a space.
            out += " "
            expected_loc = actual_loc
        out += token.text
        expected_loc += len(token.text)
    return out


##############
# macro tools


def _noexpand(context: Any) -> Node:
    # The expansion is the token itself, but it is interpreted as ‘\relax’ if it is a control
    # sequence that TeX's expansion rules would ordinarily expand.
    t = context.pop_token()
    if context.is_expandable(t.text):
        t.noexpand = True
        t.treat_as_relax = True
    return Node(tokens=[t], numArgs=0)


define_macro("\\noexpand", _noexpand)


def _expandafter(context: Any) -> Node:
    # TeX reads the token after \expandafter without expanding it, expands the token after
    # that, then puts the first token back in front of the expansion.
    t = context.pop_token()
    context.expand_once(True)  # expand only an expandable token
    return Node(tokens=[t], numArgs=0)


define_macro("\\expandafter", _expandafter)


def _firstoftwo(context: Any) -> Node:
    args = context.consume_args(2)
    return Node(tokens=args[0], numArgs=0)


define_macro("\\@firstoftwo", _firstoftwo)


def _secondoftwo(context: Any) -> Node:
    args = context.consume_args(2)
    return Node(tokens=args[1], numArgs=0)


define_macro("\\@secondoftwo", _secondoftwo)


def _ifnextchar(context: Any) -> Node:
    """Expand to the second argument when the next non-space symbol is the first, else the third."""
    args = context.consume_args(3)  # symbol, if, else
    context.consume_spaces()
    next_token = context.future()
    if len(args[0]) == 1 and args[0][0].text == next_token.text:
        return Node(tokens=args[1], numArgs=0)
    return Node(tokens=args[2], numArgs=0)


define_macro("\\@ifnextchar", _ifnextchar)


def _text_or_math(context: Any) -> Node:
    args = context.consume_args(2)
    if context.mode == "text":
        return Node(tokens=args[0], numArgs=0)
    return Node(tokens=args[1], numArgs=0)


define_macro("\\TextOrMath", _text_or_math)


def _next_char_number(context: Any) -> tuple[int | None, str]:
    num_str = context.future().text
    if num_str == "EOF":
        return None, ""
    return TABLES.digitToNumber.get(num_str[0:1]), num_str


def _append_char_numbers(number: float, num_str: str, base: int) -> float:
    for i in range(1, len(num_str)):
        digit = TABLES.digitToNumber.get(num_str[i])
        if digit is None:
            return math.nan
        number *= base
        number += digit
    return number


def _char(context: Any) -> str:
    """\\char makes a literal character; the Parser deals with the \\@char it expands to."""
    token = context.pop_token()
    base = None
    number: Any = ""
    if token.text == "'":
        base = 8
        token = context.pop_token()
    elif token.text == '"':
        base = 16
        token = context.pop_token()
    elif token.text == "`":
        token = context.pop_token()
        if token.text[0:1] == "\\":
            number = ord(token.text[1])
        elif token.text == "EOF":
            raise ParseError("\\char` missing argument")
        else:
            number = ord(token.text[0])
    else:
        base = 10
    if base:
        # Parse a number in the given base, starting with the first `token`.
        num_str = token.text
        number = TABLES.digitToNumber.get(num_str[0:1])
        if number is None or number >= base:
            raise ParseError(f"Invalid base-{base} digit {token.text}")
        number = _append_char_numbers(number, num_str, base)
        digit, num_str = _next_char_number(context)
        while digit is not None and digit < base:
            number *= base
            number += digit
            number = _append_char_numbers(number, num_str, base)
            context.pop_token()
            digit, num_str = _next_char_number(context)
    return f"\\@char{{{num_to_str(number)}}}"


define_macro("\\char", _char)


def _dots(context: Any) -> str:
    """AMSMath's automatic \\dots, based on its \\mdots@@ macro."""
    thedots = "\\dotso"
    nxt = context.expand_after_future().text
    if nxt in TABLES.dotsByToken:
        thedots = TABLES.dotsByToken[nxt]
    elif nxt[0:4] == "\\not":
        thedots = "\\dotsb"
    elif nxt in symbols()["math"]:
        if symbols()["math"][nxt]["group"] in ("bin", "rel"):
            thedots = "\\dotsb"
    return thedots


define_macro("\\dots", _dots)


def _dotso(context: Any) -> str:
    nxt = context.future().text
    return "\\ldots\\," if nxt in TABLES.spaceAfterDots else "\\ldots"


define_macro("\\dotso", _dotso)


def _dotsc(context: Any) -> str:
    nxt = context.future().text
    # \dotsc uses \extra@ but not \extrap@, so it checks for ';' and '.' but not ','.
    return "\\ldots\\," if nxt in TABLES.spaceAfterDots and nxt != "," else "\\ldots"


define_macro("\\dotsc", _dotsc)


def _cdots(context: Any) -> str:
    nxt = context.future().text
    return "\\@cdots\\," if nxt in TABLES.spaceAfterDots else "\\@cdots"


define_macro("\\cdots", _cdots)


def _tag_literal(context: Any) -> str:
    if context.macros.get("\\df@tag"):
        raise ParseError("Multiple \\tag")
    return "\\gdef\\df@tag{\\text{#1}}"


define_macro("\\tag@literal", _tag_literal)


_VERT = js_re(r"/\|\||\||\\\|/g")


def _replace_vert(arg_str: str, match: Any) -> str:
    """A helper for \\Braket and \\Set."""
    ch = "\\vert" if match[0][0] == "|" else "\\Vert"
    replace_str = f"}}\\,\\middle{ch}\\,{{"
    return arg_str[: match.start()] + replace_str + arg_str[match.start() + len(match[0]) :]


def _braket(context: Any) -> str:
    arg_str = _recreate_arg_str(context)
    last_index = 0
    while True:
        match = _VERT.py.search(arg_str, last_index)
        if match is None:
            break
        last_index = match.end()
        arg_str = _replace_vert(arg_str, match)
    return "\\left\\langle{" + arg_str + "}\\right\\rangle"


define_macro("\\Braket", _braket)


def _set(context: Any) -> str:
    arg_str = _recreate_arg_str(context)
    match = _VERT.py.search(arg_str)
    if match:
        arg_str = _replace_vert(arg_str, match)
    return "\\left\\{\\:{" + arg_str + "}\\:\\right\\}"


define_macro("\\Set", _set)


_FIRST_VERT = js_re(r"/\|/")


def _set_lower(context: Any) -> str:
    arg_str = _recreate_arg_str(context)
    return "\\{{" + _FIRST_VERT.replace(arg_str, "}\\mid{") + "}\\}"


define_macro("\\set", _set_lower)


_TRAILING_COMMA_SPACE = js_re(r"/\\,$/")


def _pdv_helper(args: list) -> tuple[str, str, str]:
    numerator = args[0][0].text
    denoms = string_from_arg(args[1]).split(",")
    power = str(len(denoms))
    num_op = "\\partial" if power == "1" else f"\\partial^{power}"
    denominator = ""
    for e in denoms:
        denominator += "\\partial " + trim(e) + "\\,"
    return numerator, num_op, _TRAILING_COMMA_SPACE.replace(denominator, "")


def _pdv_numerator(context: Any) -> str:
    numerator, num_op, denominator = _pdv_helper(context.consume_args(2))
    return f"\\frac{{{num_op} {numerator}}}{{{denominator}}}"


define_macro("\\pdv@numerator", _pdv_numerator)


def _pdv_next(context: Any) -> str:
    numerator, num_op, denominator = _pdv_helper(context.consume_args(2))
    return f"\\frac{{{num_op}}}{{{denominator}}} {numerator}"


define_macro("\\pdv@next", _pdv_next)
