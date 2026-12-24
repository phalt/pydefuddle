"""Port of upstream temml's ``src/MacroExpander.js``, the gullet where macros are expanded."""

from typing import Any

from pydefuddle._js import js_re
from pydefuddle.temml._nodes import Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import FUNCTIONS
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.lexer import Lexer, SourceLocation, Token
from pydefuddle.temml.macros import builtin_macros
from pydefuddle.temml.namespace import Namespace
from pydefuddle.temml.symbols import symbols

_ARG_NUMBER = js_re(r"/^[1-9]$/")


class MacroExpander:
    """Expands macros until only non-macro tokens remain."""

    def __init__(self, text: str, settings: Any, mode: str):
        self.settings = settings
        self.expansion_count = 0
        self.feed(text)
        # Make new global namespace
        self.macros = Namespace(builtin_macros(), settings.macros)
        self.mode = mode
        self.stack: list[Token] = []  # contains tokens in REVERSE order

    def feed(self, text: str) -> None:
        self.lexer = Lexer(text, self.settings)

    def switch_mode(self, new_mode: str) -> None:
        self.mode = new_mode

    def begin_group(self) -> None:
        self.macros.begin_group()

    def end_group(self) -> None:
        self.macros.end_group()

    def future(self) -> Token:
        """The topmost token on the stack, without expanding it."""
        if not self.stack:
            self.push_token(self.lexer.lex())
        return self.stack[-1]

    def pop_token(self) -> Token:
        self.future()  # ensure non-empty stack
        return self.stack.pop()

    def push_token(self, token: Token) -> None:
        self.stack.append(token)

    def push_tokens(self, tokens: list[Token]) -> None:
        self.stack.extend(tokens)

    def scan_argument(self, is_optional: bool) -> Token | None:
        """Find a macro argument without expanding, and append its tokens to the stack."""
        if is_optional:
            self.consume_spaces()  # \@ifnextchar gobbles any space following it
            if self.future().text != "[":
                return None
            start = self.pop_token()  # don't include [ in tokens
            tokens, _, end = self.consume_arg(["]"])
        else:
            tokens, start, end = self.consume_arg()

        # indicate the end of an argument
        self.push_token(Token("EOF", end.loc))

        self.push_tokens(tokens)
        return Token("", SourceLocation.range(start, end))

    def consume_spaces(self) -> None:
        while True:
            token = self.future()
            if token.text == " ":
                self.stack.pop()
            else:
                break

    def consume_arg(self, delims: list[str] | None = None) -> tuple[list[Token], Token, Token]:
        """One argument from the token stream, with its start and end token."""
        tokens: list[Token] = []
        is_delimited = bool(delims)
        if not is_delimited:
            # TeX doesn't use single spaces as undelimited arguments, so ignore spaces between them.
            self.consume_spaces()
        start = self.future()
        depth = 0
        match = 0
        while True:
            tok = self.pop_token()
            tokens.append(tok)
            if tok.text == "{":
                depth += 1
            elif tok.text == "}":
                depth -= 1
                if depth == -1:
                    raise ParseError("Extra }", tok)
            elif tok.text == "EOF":
                raise ParseError(
                    "Unexpected end of input in a macro argument, expected '"
                    + (delims[match] if delims and is_delimited else "}")
                    + "'",
                    tok,
                )
            if delims and is_delimited:
                if (depth == 0 or (depth == 1 and delims[match] == "{")) and tok.text == delims[match]:
                    match += 1
                    if match == len(delims):
                        del tokens[len(tokens) - match :]  # don't include delims in tokens
                        break
                else:
                    match = 0
            if not (depth != 0 or is_delimited):
                break
        # The outermost braces enclosing the argument are removed.
        if start.text == "{" and tokens[-1].text == "}":
            tokens.pop()
            del tokens[0]
        tokens.reverse()  # to fit in with stack order
        return tokens, start, tok

    def consume_args(self, num_args: int, delimiters: list[list[str]] | None = None) -> list[list[Token]]:
        if delimiters:
            if len(delimiters) != num_args + 1:
                raise ParseError("The length of delimiters doesn't match the number of args!")
            delims = delimiters[0]
            for delim in delims:
                tok = self.pop_token()
                if delim != tok.text:
                    raise ParseError("Use of the macro doesn't match its definition", tok)

        args = []
        for i in range(num_args or 0):
            args.append(self.consume_arg(delimiters[i + 1] if delimiters else None)[0])
        return args

    def expand_once(self, expandable_only: bool = False) -> int | bool:
        """Expand the next token once, or return ``False`` when it cannot be expanded."""
        top_token = self.pop_token()
        name = top_token.text
        expansion = None if top_token.noexpand else self._get_expansion(name)
        if expansion is None or (expandable_only and expansion.unexpandable):
            if expandable_only and expansion is None and name[0:1] == "\\" and not self.is_defined(name):
                raise ParseError("Undefined control sequence: " + name)
            self.push_token(top_token)
            return False
        self.expansion_count += 1
        if self.expansion_count > self.settings.max_expand:
            raise ParseError("Too many expansions: infinite loop or need to increase maxExpand setting")
        tokens = expansion.tokens
        args = self.consume_args(expansion.numArgs, expansion.delimiters)
        if expansion.numArgs:
            # paste arguments in place of the placeholders
            tokens = list(tokens)  # make a shallow copy
            i = len(tokens) - 1
            while i >= 0:
                tok = tokens[i]
                if tok.text == "#":
                    if i == 0:
                        raise ParseError("Incomplete placeholder at end of macro body", tok)
                    i -= 1
                    tok = tokens[i]  # next token on stack
                    if tok.text == "#":
                        del tokens[i + 1]  # ## → #, drop first #
                    elif _ARG_NUMBER.test(tok.text):
                        # replace the placeholder with the indicated argument
                        tokens[i : i + 2] = args[int(tok.text) - 1]
                    else:
                        raise ParseError("Not a valid argument number", tok)
                i -= 1
        # Concatenate expansion onto top of stack.
        self.push_tokens(tokens)
        return len(tokens)

    def expand_after_future(self) -> Token:
        self.expand_once()
        return self.future()

    def expand_next_token(self) -> Token:
        """Expand the first token repeatedly, then return the first non-expandable token."""
        while True:
            if self.expand_once() is False:  # fully expanded
                token = self.stack.pop()
                # The token after \noexpand is interpreted as if its meaning were ‘\relax’
                if token.treat_as_relax:
                    token.text = "\\relax"
                return token

    def expand_macro(self, name: str) -> list[Token] | None:
        return self.expand_tokens([Token(name)]) if self.macros.has(name) else None

    def expand_tokens(self, tokens: list[Token]) -> list[Token]:
        """The given tokens fully expanded. The input is reversed, the output is not."""
        output = []
        old_stack_length = len(self.stack)
        self.push_tokens(tokens)
        while len(self.stack) > old_stack_length:
            # Expand only expandable tokens
            if self.expand_once(True) is False:  # fully expanded
                token = self.stack.pop()
                if token.treat_as_relax:
                    # the expansion of \noexpand is the token itself
                    token.noexpand = False
                    token.treat_as_relax = False
                output.append(token)
        return output

    def expand_macro_as_text(self, name: str) -> str | None:
        tokens = self.expand_macro(name)
        return "".join(token.text for token in tokens) if tokens is not None else tokens

    def _get_expansion(self, name: str) -> Node | None:
        """The expanded macro as a reversed list of tokens and an argument count."""
        definition = self.macros.get(name)
        if definition is None:
            return None
        # A single character with a catcode other than 13 (active) is not expanded.
        if len(name) == 1:
            catcode = self.lexer.catcodes.get(name)
            if catcode is not None and catcode != 13:
                return None
        expansion = definition(self) if callable(definition) else definition
        if isinstance(expansion, str):
            num_args = 0
            if "#" in expansion:
                stripped = expansion.replace("##", "")
                while ("#" + str(num_args + 1)) in stripped:
                    num_args += 1
            body_lexer = Lexer(expansion, self.settings)
            tokens = []
            tok = body_lexer.lex()
            while tok.text != "EOF":
                tokens.append(tok)
                tok = body_lexer.lex()
            tokens.reverse()  # to fit in with stack using push and pop
            return Node(tokens=tokens, numArgs=num_args)
        return expansion

    def is_defined(self, name: str) -> bool:
        """Whether a command is a macro, a function, a symbol or one of the implicit commands."""
        return (
            self.macros.has(name)
            or name in FUNCTIONS
            or name in symbols()["math"]
            or name in symbols()["text"]
            or name in TABLES.implicitCommands
        )

    def is_expandable(self, name: str) -> bool:
        macro = self.macros.get(name)
        if macro is not None:
            return isinstance(macro, str) or callable(macro) or not macro.unexpandable
        return name in FUNCTIONS and not FUNCTIONS[name].primitive
