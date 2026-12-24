"""Port of upstream temml's ``src/Lexer.js``, ``src/SourceLocation.js`` and ``src/Token.js``."""

from __future__ import annotations

from typing import Any

from pydefuddle._js import js_re
from pydefuddle.temml.errors import ParseError

_SPACE = "[ \r\n\t]"
_CONTROL_WORD = "\\\\[a-zA-Z@]+"
_CONTROL_SYMBOL = "\\\\[^\ud800-\udfff]"
_CONTROL_WORD_WHITESPACE = f"({_CONTROL_WORD}){_SPACE}*"
_CONTROL_SPACE = "\\\\(\n|[ \r\t]+\n?)[ \r\t]*"
_COMBINING_MARK = "[\u0300-\u036f]"
COMBINING_DIACRITICAL_MARKS_END = js_re(f"{_COMBINING_MARK}+$", "")

_TOKEN_REGEX = js_re(
    f"({_SPACE}+)|"  # whitespace
    f"{_CONTROL_SPACE}|"  # whitespace
    "([!-\\[\\]-\u2027\u202a-\ud7ff\uf900-\uffff]"  # single codepoint
    f"{_COMBINING_MARK}*"  # ...plus accents
    "|[\ud800-\udbff][\udc00-\udfff]"  # surrogate pair
    f"{_COMBINING_MARK}*"  # ...plus accents
    "|\\\\verb\\*([^]).*?\\4"  # \verb*
    "|\\\\verb([^*a-zA-Z]).*?\\5"  # \verb unstarred
    f"|{_CONTROL_WORD_WHITESPACE}"  # \macroName + spaces
    f"|{_CONTROL_SYMBOL})",  # \\, \', etc.
    "g",
)


class SourceLocation:
    """A range in the input of a lexer, for error reporting. Immutable."""

    __slots__ = ("lexer", "start", "end")

    def __init__(self, lexer: Any, start: int, end: int):
        self.lexer = lexer
        self.start = start
        self.end = end

    @staticmethod
    def range(first: Any, second: Any = None) -> SourceLocation | None:
        if second is None:
            return first.loc if first is not None else None
        if first is None or first.loc is None or second.loc is None or first.loc.lexer is not second.loc.lexer:
            return None
        return SourceLocation(first.loc.lexer, first.loc.start, second.loc.end)


class Token:
    """The text of a token plus its position, which may be absent for a synthetic token."""

    __slots__ = ("text", "loc", "noexpand", "treat_as_relax")

    def __init__(self, text: str, loc: SourceLocation | None = None):
        self.text = text
        self.loc = loc
        self.noexpand = False
        self.treat_as_relax = False

    def range(self, end_token: Token, text: str) -> Token:
        return Token(text, SourceLocation.range(self, end_token))

    def __repr__(self) -> str:
        return f"Token({self.text!r})"


class Lexer:
    """Turns the input into tokens, from any starting point, so the parser can backtrack."""

    def __init__(self, text: str, settings: Any):
        self.input = text
        self.settings = settings
        self.last_index = 0
        # Category codes. The lexer only supports comment characters (14) for now.
        # MacroExpander additionally distinguishes active (13).
        self.catcodes = {"%": 14, "~": 13}

    def set_catcode(self, char: str, code: int) -> None:
        self.catcodes[char] = code

    def lex(self) -> Token:
        text = self.input
        pos = self.last_index
        if pos == len(text):
            return Token("EOF", SourceLocation(self, pos, pos))
        match = _TOKEN_REGEX.py.search(text, pos)
        if match is None or match.start() != pos:
            raise ParseError(
                f"Unexpected character: '{text[pos]}'",
                Token(text[pos], SourceLocation(self, pos, pos + 1)),
            )
        self.last_index = match.end()
        token_text = match[6] or match[3] or ("\\ " if match[2] else " ")

        if self.catcodes.get(token_text) == 14:
            nl_index = text.find("\n", self.last_index)
            if nl_index == -1:
                self.last_index = len(text)  # EOF
                if self.settings.strict:
                    raise ParseError(
                        "% comment has no terminating newline; LaTeX would "
                        "fail because of commenting the end of math mode"
                    )
            else:
                self.last_index = nl_index + 1
            return self.lex()

        return Token(token_text, SourceLocation(self, pos, self.last_index))
