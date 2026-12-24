"""JavaScript string and regular expression semantics for code ported from upstream.

Upstream patterns are copied verbatim, for example ``js_re(r"/^\\s+$/g")``. ``js_re``
translates the parts of the syntax that mean something different in Python: ``\\s``,
``\\d``, ``\\w``, ``\\b``, ``.``, ``^`` and ``$``.
"""

import re
import unicodedata
from collections.abc import Callable, Iterator
from functools import lru_cache
from typing import Any
from urllib.parse import quote, unquote_to_bytes

WHITESPACE = (
    "\t\n\x0b\x0c\r \xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000\ufeff"
)
_SPACE = r"\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
_LINE_END = r"\n\r\u2028\u2029"
_CLASS_ESCAPES = {"s": _SPACE, "d": "0-9", "w": "A-Za-z0-9_"}


@lru_cache(maxsize=None)
def _unicode_category(prefix: str) -> str:
    """Character class body for ``\\p{prefix}``, built once from ``unicodedata``."""
    ranges: list[str] = []
    start = None
    for code in range(0x110001):
        inside = code < 0x110000 and unicodedata.category(chr(code)).startswith(prefix)
        if inside and start is None:
            start = code
        elif not inside and start is not None:
            ranges.append(f"\\U{start:08x}-\\U{code - 1:08x}")
            start = None
    return "".join(ranges)


def _negated_class_in_class(body: str) -> str:
    """Complement of a class body, for ``[\\s\\S]`` and similar."""
    inside = re.compile(f"[{body}]")
    ranges: list[str] = []
    start = 0
    for code in range(0x3001):
        if inside.match(chr(code)):
            if code > start:
                ranges.append(f"\\u{start:04x}-\\u{code - 1:04x}")
            start = code + 1
    if inside.match("\ufeff"):
        ranges.append(f"\\u{start:04x}-\\ufefe\\uff00-\\U0010ffff")
    else:
        ranges.append(f"\\u{start:04x}-\\U0010ffff")
    return "".join(ranges)


_NEGATED = {k.upper(): _negated_class_in_class(v) for k, v in _CLASS_ESCAPES.items()}


def translate_pattern(source: str, multiline: bool = False) -> str:
    """Translate the body of a JavaScript regular expression to Python syntax."""
    out: list[str] = []
    i = 0
    in_class = False
    while i < len(source):
        ch = source[i]
        if ch == "\\":
            nxt = source[i + 1]
            i += 2
            if nxt in _CLASS_ESCAPES:
                body = _CLASS_ESCAPES[nxt]
                out.append(body if in_class else f"[{body}]")
            elif nxt in _NEGATED:
                out.append(_NEGATED[nxt] if in_class else f"[^{_CLASS_ESCAPES[nxt.lower()]}]")
            elif nxt in "pP" and source[i : i + 1] == "{":
                end = source.index("}", i)
                body = _unicode_category(source[i + 1 : end])
                out.append(body if in_class else f"[{'^' if nxt == 'P' else ''}{body}]")
                i = end + 1
            elif nxt == "b" and not in_class:
                out.append(r"(?a:\b)")
            elif nxt == "B" and not in_class:
                out.append(r"(?a:\B)")
            elif nxt == "u" and source[i : i + 1] == "{":
                end = source.index("}", i)
                out.append(f"\\U{int(source[i + 1 : end], 16):08x}")
                i = end + 1
            elif nxt == "k" and source[i : i + 1] == "<":
                end = source.index(">", i)
                out.append(f"(?P={source[i + 1 : end]})")
                i = end + 1
            elif nxt == "0" and not source[i : i + 1].isdigit():
                out.append(r"\x00")
            elif nxt.isalnum():
                out.append("\\" + nxt)
            else:
                out.append(re.escape(nxt))
        elif in_class:
            if ch == "]":
                in_class = False
            out.append("\\" + ch if ch in "[&~|" else ch)
            i += 1
        elif ch == "[":
            if source.startswith("[^]", i):
                out.append(r"[\s\S]")
                i += 3
                continue
            in_class = True
            out.append(ch)
            i += 1
            if source[i : i + 1] == "^":
                out.append("^")
                i += 1
        elif ch == ".":
            out.append(f"[^{_LINE_END}]")
            i += 1
        elif ch == "^":
            out.append(f"(?<![^{_LINE_END}])" if multiline else r"\A")
            i += 1
        elif ch == "$":
            out.append(f"(?![^{_LINE_END}])" if multiline else r"\Z")
            i += 1
        elif source.startswith("(?<", i) and source[i + 3 : i + 4] not in ("=", "!"):
            out.append("(?P<")
            i += 3
        else:
            out.append(ch)
            i += 1
    return "".join(out)


Replacement = str | Callable[[re.Match[str]], str]


class JsRegExp:
    """A compiled pattern with the ``RegExp`` and ``String`` methods upstream uses."""

    __slots__ = ("source", "is_global", "py")

    def __init__(self, source: str, flags: str = ""):
        self.source = source
        self.is_global = "g" in flags
        py_flags = 0
        if "i" in flags:
            # Python folds "K" (Kelvin sign) to "k", and JavaScript doesn't. ASCII mode stops that.
            has_unicode = not source.isascii() or re.search(r"\\u(?!00[0-7])|\\p", source)
            py_flags |= re.I if has_unicode else re.I | re.A
        body = translate_pattern(source, "m" in flags)
        if "s" in flags:
            body = body.replace(f"[^{_LINE_END}]", r"[\s\S]")
        self.py = re.compile(body, py_flags)

    def __repr__(self) -> str:
        return f"JsRegExp({self.source!r})"

    def test(self, text: str) -> bool:
        """``regex.test(text)``, without the ``lastIndex`` state of a global regex."""
        return self.py.search(text) is not None

    def match(self, text: str) -> re.Match[str] | None:
        """``text.match(regex)`` for a regex without ``g``. Unset groups are ``None``."""
        return self.py.search(text)

    def match_all(self, text: str) -> list[str]:
        """``text.match(regex) || []`` for a regex with ``g``."""
        return [m.group(0) for m in self.finditer(text)]

    def finditer(self, text: str) -> Iterator[re.Match[str]]:
        """``text.matchAll(regex)``."""
        # Not ``re.finditer``: after an empty match it retries at the same position.
        position = 0
        while position <= len(text) and (m := self.py.search(text, position)):
            yield m
            position = m.end() + (m.start() == m.end())

    def search(self, text: str) -> int:
        """``text.search(regex)``."""
        m = self.py.search(text)
        return m.start() if m else -1

    def replace(self, text: str, replacement: Replacement) -> str:
        """``text.replace(regex, replacement)``. Replaces all matches only with ``g``."""
        expand = _expand(replacement) if isinstance(replacement, str) else replacement
        out = []
        end = 0
        for m in self.finditer(text):
            out += (text[end : m.start()], expand(m))
            end = m.end()
            if not self.is_global:
                break
        return "".join(out) + text[end:] if out else text

    def split(self, text: str) -> list[str]:
        """``text.split(regex)``. An empty string gives ``[""]``, as in JavaScript."""
        return [part if part is not None else "" for part in self.py.split(text)]


def _expand(template: str) -> Callable[[re.Match[str]], str]:
    if "$" not in template:
        return lambda _m: template

    def expand(m: re.Match[str]) -> str:
        def one(t: re.Match[str]) -> str:
            key = t.group(1)
            if key == "$":
                return "$"
            if key == "&":
                return m.group(0)
            return m.group(int(key)) or ""

        return re.sub(r"\$(\$|&|[1-9])", one, template)

    return expand


@lru_cache(maxsize=None)
def js_re(literal: str, flags: str | None = None) -> JsRegExp:
    """Compile a JavaScript regex literal such as ``/a+/gi``.

    Pass ``flags`` to compile a bare source, as ``new RegExp(source, flags)`` does.
    """
    if flags is not None:
        return JsRegExp(literal, flags)
    end = literal.rindex("/")
    if literal[0] != "/" or end == 0:
        raise ValueError(f"not a regex literal: {literal!r}")
    return JsRegExp(literal[1:end], literal[end + 1 :])


def trim(text: str) -> str:
    """``text.trim()``. Python's ``str.strip()`` strips a different set of characters."""
    return text.strip(WHITESPACE)


_INT = re.compile(rf"[{_SPACE}]*([+-]?[0-9]+)")
_FLOAT = re.compile(rf"[{_SPACE}]*([+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)")


def parse_int(text: str | None) -> int | None:
    """``parseInt(text, 10)``, with ``None`` for ``NaN``."""
    m = _INT.match(text or "")
    return int(m.group(1)) if m else None


def parse_float(text: str | None) -> float | None:
    """``parseFloat(text)``, with ``None`` for ``NaN``."""
    m = _FLOAT.match(text or "")
    return float(m.group(1)) if m else None


def encode_uri_component(text: str) -> str:
    return quote(text, safe="-_.!~*'()")


def decode_uri_component(text: str) -> str:
    """``decodeURIComponent(text)``. Raises ``ValueError`` where JavaScript throws."""
    if re.search(r"%(?![0-9A-Fa-f]{2})", text):
        raise ValueError("URI malformed")
    return unquote_to_bytes(text).decode("utf-8")


_ASTRAL = re.compile("[\U00010000-\U0010ffff]")


def _surrogate_pair(m: re.Match[str]) -> str:
    code = ord(m[0]) - 0x10000
    return chr(0xD800 + (code >> 10)) + chr(0xDC00 + (code & 0x3FF))


def utf16(text: str) -> str:
    """``text`` with one character per UTF-16 unit, so lengths and offsets equal those in JavaScript."""
    return text if text.isascii() else _ASTRAL.sub(_surrogate_pair, text)


def from_utf16(text: str) -> str:
    """The inverse of :func:`utf16`. Python can't write half a character, so it becomes U+FFFD."""
    return text if text.isascii() else text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def slice_utf16(text: str, limit: int, ellipsis: str = "") -> str:
    """``text.slice(0, limit)``, followed by ``ellipsis`` if that cuts the text."""
    units = utf16(text)
    return from_utf16(units[:limit]) + ellipsis if len(units) > limit else text


def is_number(value: Any) -> bool:
    """``typeof value === 'number'``"""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def truthy(value: Any) -> bool:
    """JavaScript truthiness, where every object counts as true, an empty one included."""
    return bool(value) or isinstance(value, (list, dict))


def js_or(*values: Any) -> Any:
    """``a || b || ...``: the first value JavaScript reads as true, else the last one."""
    return next((value for value in values if truthy(value)), values[-1])


def js_get(value: Any, *keys: str) -> Any:
    """``value?.a?.b``: the nested property, or ``None`` where JavaScript gives ``undefined``."""
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def js_string(value: Any) -> str:
    """``String(value)`` for the values a JSON response can hold."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, dict):
        return "[object Object]"
    if isinstance(value, list):
        return ",".join("" if item is None else js_string(item) for item in value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)
