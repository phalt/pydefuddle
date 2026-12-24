"""Port of upstream temml's ``src/ParseError.js``."""

from typing import Any

from pydefuddle._js import js_re
from pydefuddle.temml._nodes import prop

_EVERY_CHARACTER = js_re(r"/[^]/g")


class ParseError(Exception):
    """An error in the expression the caller provided, as opposed to an internal one."""

    def __init__(self, message: str, token: Any = None):
        error = " " + message
        start = None
        loc = None if token is None or token is False else prop(token, "loc")
        if loc is not None and loc.start <= loc.end:
            text = loc.lexer.input
            start = loc.start
            end = loc.end
            error += " at end of input: " if start == len(text) else f" at position {start + 1}: \n"
            # Underline the token in question with combining underscores.
            underlined = _EVERY_CHARACTER.replace(text[start:end], "$&\u0332")
            left = "…" + text[start - 15 : start] if start > 15 else text[:start]
            right = text[end : end + 15] + "…" if end + 15 < len(text) else text[end:]
            error += left + underlined + right
        super().__init__(error)
        self.error = error
        self.position = start

    def __str__(self) -> str:
        return "ParseError: " + self.error
