"""Port of upstream temml's ``src/utils.js``, plus the JavaScript number formatting it relies on."""

import math
import re
from decimal import Decimal
from typing import Any

from pydefuddle._js import WHITESPACE, js_re

_UPPERCASE = js_re(r"/([A-Z])/g")
_ESCAPE_LOOKUP = {"&": "&amp;", ">": "&gt;", "<": "&lt;", '"': "&quot;", "'": "&#x27;"}
_ESCAPE_REGEX = js_re(r"/[&><\"']/g")
_PROTOCOL = js_re(r"/^[\x00-\x20]*([^\\/#?]*?)(:|&#0*58|&#x0*3a|&colon)/i")
_SCHEME = js_re(r"/^[a-zA-Z][a-zA-Z0-9+\-.]*$/")

# Identify short letters. Used for accents and \cancelto.
SMALLS = "acegıȷmnopqrsuvwxyzαγεηικμνοπρςστυχωϕ𝐚𝐜𝐞𝐠𝐦𝐧𝐨𝐩𝐪𝐫𝐬𝐮𝐯𝐰𝐱𝐲𝐳"


def hyphenate(text: str) -> str:
    return _UPPERCASE.replace(text, "-$1").lower()


def escape(text: Any) -> str:
    return _ESCAPE_REGEX.replace(js_string(text), lambda m: _ESCAPE_LOOKUP[m[0]])


def get_base_elem(group: Any) -> Any:
    """The innermost element of a group, unwrapping single-element ordgroups and colors."""
    if group.type == "ordgroup":
        return get_base_elem(group.body[0]) if len(group.body) == 1 else group
    if group.type == "color":
        return get_base_elem(group.body[0]) if len(group.body) == 1 else group
    if group.type == "font":
        return get_base_elem(group.body)
    return group


def is_character_box(group: Any) -> bool:
    base_elem = get_base_elem(group)
    return base_elem.type in ("mathord", "textord", "atom")


def protocol_from_url(url: str) -> str | None:
    """The protocol of a URL, ``"_relative"`` when it has none, or ``None`` when it is invalid."""
    protocol = _PROTOCOL.match(url)
    if not protocol:
        return "_relative"
    if protocol[2] != ":":
        return None
    if not _SCHEME.test(protocol[1]):
        return None
    return protocol[1].lower()


def to_fixed(value: float, digits: int) -> str:
    """``Number.prototype.toFixed``, which rounds half away from zero on the exact value."""
    if value != value or math.isinf(value):
        return num_to_str(value)
    return str(round(Decimal(value), digits))


def js_round(value: float) -> float:
    """``utils.round``: the value to four decimal places."""
    return float(to_fixed(value, 4))


_EXPONENT = re.compile(r"e([+-])0(\d)$")


def js_string(value: Any) -> str:
    """``String(value)`` for the values this port interpolates into markup."""
    if value is None:
        return "undefined"
    if isinstance(value, bool | int | float):
        return num_to_str(value)
    if isinstance(value, list):
        return ",".join("" if item is None else js_string(item) for item in value)
    return value


def num_to_str(value: float | int) -> str:
    """A number as JavaScript writes it in a string."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if value != value:
        return "NaN"
    if value == math.inf:
        return "Infinity"
    if value == -math.inf:
        return "-Infinity"
    if value == int(value) and abs(value) < 1e21:
        return str(int(value))
    return _EXPONENT.sub(r"e\1\2", repr(value))


def code_point_at(text: str, index: int = 0) -> int | None:
    """``String.prototype.codePointAt`` over text held one character per UTF-16 unit."""
    if index >= len(text):
        return None
    first = ord(text[index])
    if 0xD800 <= first <= 0xDBFF and index + 1 < len(text):
        second = ord(text[index + 1])
        if 0xDC00 <= second <= 0xDFFF:
            return (first - 0xD800) * 0x400 + second - 0xDC00 + 0x10000
    return first


def from_code_point(*codes: int) -> str:
    """``String.fromCodePoint``, giving one character per UTF-16 unit."""
    out = []
    for code in codes:
        if not 0 <= code <= 0x10FFFF:
            raise ValueError(f"Invalid code point {code}")  # a RangeError upstream
        if code > 0xFFFF:
            code -= 0x10000
            out.append(chr(0xD800 + (code >> 10)))
            out.append(chr(0xDC00 + (code & 0x3FF)))
        else:
            out.append(chr(code))
    return "".join(out)


_SURROGATE_PAIR = re.compile("[\ud800-\udbff][\udc00-\udfff]")


def _astral(match: re.Match[str]) -> str:
    high, low = ord(match[0][0]), ord(match[0][1])
    return chr(0x10000 + ((high - 0xD800) << 10) + (low - 0xDC00))


def from_utf16(text: str) -> str:
    """Join the surrogate pairs of a UTF-16 string. A lone surrogate stays, as it does in JavaScript."""
    return text if text.isascii() else _SURROGATE_PAIR.sub(_astral, text)


_NUMERIC = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z")
_RADIX = {"0x": 16, "0X": 16, "0o": 8, "0O": 8, "0b": 2, "0B": 2}


def js_number(value: str) -> float:
    """``Number(value)`` for a string, with ``nan`` where JavaScript gives ``NaN``."""
    text = value.strip(WHITESPACE)
    if text == "":
        return 0.0
    if text in ("Infinity", "+Infinity"):
        return math.inf
    if text == "-Infinity":
        return -math.inf
    radix = _RADIX.get(text[:2])
    if radix:
        try:
            return float(int(text[2:], radix))
        except ValueError:
            return math.nan
    return float(text) if _NUMERIC.match(text) else math.nan


def js_is_nan(value: Any) -> bool:
    """``isNaN(value)``, which first converts its argument to a number."""
    if isinstance(value, str):
        return math.isnan(js_number(value))
    if value is None:
        return True
    if isinstance(value, bool):
        return False
    if isinstance(value, int | float):
        return math.isnan(value)
    return True


def js_truthy(value: Any) -> bool:
    """JavaScript truthiness: an empty list or an empty node object is true, unlike in Python."""
    if value is None or value is False:
        return False
    if isinstance(value, bool):
        return True
    if isinstance(value, int | float):
        return value == value and value != 0
    if isinstance(value, str):
        return value != ""
    return True


def between(code_point: int | None, low: int, high: int) -> bool:
    """``low < codePoint && codePoint < high``, false for a missing code point as in JavaScript."""
    return code_point is not None and low < code_point < high
