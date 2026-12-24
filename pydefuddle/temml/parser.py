"""Port of upstream temml's ``src/Parser.js``."""

from typing import Any

from pydefuddle._js import js_re
from pydefuddle.temml._nodes import Args, Node
from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.define import ENVIRONMENTS, FUNCTIONS  # noqa: F401  (ENVIRONMENTS for handlers)
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.lexer import COMBINING_DIACRITICAL_MARKS_END, SourceLocation, Token
from pydefuddle.temml.macro_expander import MacroExpander
from pydefuddle.temml.symbols import symbols
from pydefuddle.temml.units import valid_unit

_SIZE_REGEX = js_re(r"/([-+]?) *(\d+(?:\.\d*)?|\.\d+) *([a-z]{2})/")
_TEXT_REGEX = js_re(r"/^ *\\text/")
_SIZE_GROUP_REGEX = js_re(r"/^[-+]? *(?:$|\d+|\d+\.\d*|\.\d*) *[a-z]{0,2} *$/")
_VERB_REGEX = js_re(r"/^\\verb[^a-zA-Z]/")
_UNICODE_SUB_REGEX = js_re(r"/^[₊₋₌₍₎₀₁₂₃₄₅₆₇₈₉ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓᵦᵧᵨᵩᵪ]/")

END_OF_EXPRESSION = ["}", "\\endgroup", "\\end", "\\right", "\\endtoggle", "&"]


class Parser:
    """Parses a TeX expression into a parse tree."""

    def __init__(self, text: str, settings: Any, is_preamble: bool = False):
        self.mode = "math"
        # The macro expander is the gullet; its lexer is the mouth; this parser is the stomach.
        self.gullet = MacroExpander(text, settings, self.mode)
        self.settings = settings
        self.is_preamble = is_preamble
        self.leftright_depth = 0  # to report a \middle outside \left...\right
        self.prev_atom_type = ""
        self.next_token: Token | None = None

    def expect(self, text: str, consume: bool = True) -> None:
        if self.fetch().text != text:
            raise ParseError(f"Expected '{text}', got '{self.fetch().text}'", self.fetch())
        if consume:
            self.consume()

    def consume(self) -> None:
        self.next_token = None

    def fetch(self) -> Token:
        """The lookahead token, fetching the next one when there is none."""
        if self.next_token is None:
            self.next_token = self.gullet.expand_next_token()
        return self.next_token

    def switch_mode(self, new_mode: str) -> None:
        self.mode = new_mode
        self.gullet.switch_mode(new_mode)

    def parse(self) -> Any:
        # Create a group namespace for every $...$, $$...$$ and \[...\], so that a \def is
        # valid only within that pair of delimiters.
        self.gullet.begin_group()

        if self.settings.color_is_text_color:
            # Use old \color behavior (same as LaTeX's \textcolor) if requested.
            self.gullet.macros.set("\\color", "\\textcolor")

        parse = self.parse_expression(False)

        # If we succeeded, make sure there's an EOF at the end
        self.expect("EOF")

        if self.is_preamble:
            macros = dict(self.gullet.macros.current)
            self.gullet.end_group()
            return macros

        # The only local macro that we want to save is from \tag.
        tag = self.gullet.macros.get("\\df@tag")

        self.gullet.end_group()

        if tag:
            self.gullet.macros.current["\\df@tag"] = tag

        return parse

    def subparse(self, tokens: list[Token]) -> list:
        """Fully parse a separate sequence of tokens, given in reverse order, as its own job."""
        old_token = self.next_token
        self.consume()

        # Run the new job, terminating it with an excess '}'
        self.gullet.push_token(Token("}"))
        self.gullet.push_tokens(tokens)
        parse = self.parse_expression(False)
        self.expect("}")

        self.next_token = old_token

        return parse

    def parse_expression(
        self, break_on_infix: bool, break_on_token_text: str | None = None, break_on_middle: bool = False
    ) -> list:
        """An expression, which is a list of atoms."""
        body: list = []
        self.prev_atom_type = ""
        while True:
            # Ignore spaces in math mode
            if self.mode == "math":
                self.consume_spaces()
            lex = self.fetch()
            if lex.text in END_OF_EXPRESSION:
                break
            if break_on_token_text and lex.text == break_on_token_text:
                break
            if break_on_middle and lex.text == "\\middle":
                break
            if break_on_infix and lex.text in FUNCTIONS and FUNCTIONS[lex.text].infix:
                break
            atom = self.parse_atom(break_on_token_text)
            if not atom:
                break
            elif atom.type == "internal":
                continue  # Internal nodes do not appear in the parse tree
            body.append(atom)
            # Keep a record of the atom type, so that op.js can set correct spacing.
            self.prev_atom_type = atom.family if atom.type == "atom" else atom.type
        if self.mode == "text":
            self.form_ligatures(body)
        return self.handle_infix_nodes(body)

    def handle_infix_nodes(self, body: list) -> list:
        """Rewrite an infix operator such as \\over with the command that replaces it."""
        over_index = -1
        func_name = None

        for i, node in enumerate(body):
            if node.type == "infix":
                if over_index != -1:
                    raise ParseError("only one infix operator per group", node.token)
                over_index = i
                func_name = node.replaceWith

        if over_index != -1 and func_name:
            numer_body = body[:over_index]
            denom_body = body[over_index + 1 :]

            if len(numer_body) == 1 and numer_body[0].type == "ordgroup":
                numer_node = numer_body[0]
            else:
                numer_node = Node(type="ordgroup", mode=self.mode, body=numer_body)

            if len(denom_body) == 1 and denom_body[0].type == "ordgroup":
                denom_node = denom_body[0]
            else:
                denom_node = Node(type="ordgroup", mode=self.mode, body=denom_body)

            if func_name == "\\\\abovefrac":
                node = self.call_function(func_name, [numer_node, body[over_index], denom_node], [])
            else:
                node = self.call_function(func_name, [numer_node, denom_node], [])
            return [node]
        return body

    def handle_sup_subscript(self, name: str) -> Any:
        """A subscript or superscript, with nice errors. ``name`` is for error reporting."""
        symbol_token = self.fetch()
        symbol = symbol_token.text
        self.consume()
        self.consume_spaces()  # ignore spaces before sup/subscript argument
        # Skip over allowed internal nodes such as \relax
        group = self.parse_group(name)
        while group.type and group.type == "internal":
            group = self.parse_group(name)

        if not group:
            raise ParseError("Expected group after '" + symbol + "'", symbol_token)

        return group

    def format_unsupported_cmd(self, text: str) -> Node:
        """An unsupported command as text in a color node, so it shows up in the error color."""
        textord_array = [Node(type="textord", mode="text", text=ch) for ch in text]

        text_node = Node(type="text", mode=self.mode, body=textord_array)

        return Node(type="color", mode=self.mode, color=self.settings.error_color, body=[text_node])

    def parse_atom(self, break_on_token_text: str | None = None) -> Any:
        """A group with optional super- and subscripts."""
        # The body of an atom is an implicit group, so that \left(x\right)^2 works.
        base = self.parse_group("atom", break_on_token_text)

        # Internal nodes such as \relax cannot support super- or subscripts. We pick those up
        # with a blank base next round.
        if base is not None and base.type == "internal":
            return base

        # In text mode, we don't have superscripts or subscripts
        if self.mode == "text":
            return base

        # Note that base may be empty (that is, None) at this point.

        superscript = None
        subscript = None
        while True:
            # Guaranteed in math mode, so eat any spaces first.
            self.consume_spaces()

            lex = self.fetch()

            if lex.text in ("\\limits", "\\nolimits"):
                # We got a limit control
                if base is not None and base.type == "op":
                    limits = lex.text == "\\limits"
                    base.limits = limits
                    base.alwaysHandleSupSub = True
                elif base is not None and base.type == "operatorname":
                    if base.alwaysHandleSupSub:
                        base.limits = lex.text == "\\limits"
                else:
                    raise ParseError("Limit controls must follow a math operator", lex)
                self.consume()
            elif lex.text == "^":
                if superscript:
                    raise ParseError("Double superscript", lex)
                superscript = self.handle_sup_subscript("superscript")
            elif lex.text == "_":
                if subscript:
                    raise ParseError("Double subscript", lex)
                subscript = self.handle_sup_subscript("subscript")
            elif lex.text == "'":
                # We got a prime
                if superscript:
                    raise ParseError("Double superscript", lex)
                prime = Node(type="textord", mode=self.mode, text="\\prime")

                # Many primes can be grouped together, so we handle this here
                primes = [prime]
                self.consume()
                while self.fetch().text == "'":
                    primes.append(prime)
                    self.consume()
                # Combine a superscript following the primes in with them.
                if self.fetch().text == "^":
                    primes.append(self.handle_sup_subscript("superscript"))
                superscript = Node(type="ordgroup", mode=self.mode, body=primes)
            elif TABLES.uSubsAndSups.get(lex.text):
                # A Unicode subscript or superscript character, rendered as the unicode-math
                # package does: as a script of the regular characters.
                is_sub = _UNICODE_SUB_REGEX.test(lex.text)
                subsup_tokens = [Token(TABLES.uSubsAndSups[lex.text])]
                self.consume()
                # Continue fetching tokens to fill out the group.
                while True:
                    token = self.fetch().text
                    if not TABLES.uSubsAndSups.get(token):
                        break
                    if _UNICODE_SUB_REGEX.test(token) != is_sub:
                        break
                    subsup_tokens.insert(0, Token(TABLES.uSubsAndSups[token]))
                    self.consume()
                body = self.subparse(subsup_tokens)
                if is_sub:
                    subscript = Node(type="ordgroup", mode="math", body=body)
                else:
                    superscript = Node(type="ordgroup", mode="math", body=body)
            else:
                break

        if superscript or subscript:
            if base is not None and base.type == "multiscript" and not base.postscripts:
                # base is the result of a \prescript function, so write the scripts into it.
                base.postscripts = Node(sup=superscript, sub=subscript)
                return base
            from pydefuddle.temml.functions.delimiter import is_delimiter

            is_followed_by_delimiter = (
                None
                if (base is None or (base.type != "op" and base.type != "operatorname"))
                else is_delimiter(self.next_token.text)
            )
            return Node(
                type="supsub",
                mode=self.mode,
                base=base,
                sup=superscript,
                sub=subscript,
                isFollowedByDelimiter=is_followed_by_delimiter,
            )
        return base

    def parse_function(self, break_on_token_text: str | None = None, name: str | None = None) -> Any:
        """A whole function, including its base and all of its arguments."""
        token = self.fetch()
        func = token.text
        func_data = FUNCTIONS.get(func)
        if not func_data:
            return None
        self.consume()  # consume command token

        if name and name != "atom" and not func_data.allowed_in_argument:
            raise ParseError("Got function '" + func + "' with no arguments" + (" as " + name if name else ""), token)
        elif self.mode == "text" and not func_data.allowed_in_text:
            raise ParseError("Can't use function '" + func + "' in text mode", token)
        elif self.mode == "math" and func_data.allowed_in_math is False:
            raise ParseError("Can't use function '" + func + "' in math mode", token)

        prev_atom_type = self.prev_atom_type
        args, opt_args = self.parse_arguments(func, func_data)
        self.prev_atom_type = prev_atom_type
        return self.call_function(func, args, opt_args, token, break_on_token_text)

    def call_function(
        self,
        name: str,
        args: list,
        opt_args: list,
        token: Token | None = None,
        break_on_token_text: str | None = None,
    ) -> Any:
        context = Node(funcName=name, parser=self, token=token, breakOnTokenText=break_on_token_text)
        func = FUNCTIONS.get(name)
        if func and func.handler:
            return func.handler(context, Args(args), Args(opt_args))
        raise ParseError(f"No function handler for {name}")

    def parse_arguments(self, func: str, func_data: Any) -> tuple[list, list]:
        """The arguments of a function or environment. ``func`` looks like ``\\name``."""
        total_args = func_data.num_args + func_data.num_optional_args
        if total_args == 0:
            return [], []

        args: list = []
        opt_args: list = []

        for i in range(total_args):
            arg_type = func_data.arg_types[i] if func_data.arg_types else None
            is_optional = i < func_data.num_optional_args

            if (func_data.primitive and arg_type is None) or (
                # \sqrt expands into primitive if the optional argument doesn't exist
                func_data.type == "sqrt" and i == 1 and opt_args[0] is None
            ):
                arg_type = "primitive"

            arg = self.parse_group_of_type(f"argument to '{func}'", arg_type, is_optional)
            if is_optional:
                opt_args.append(arg)
            elif arg is not None:
                args.append(arg)
            else:
                raise ParseError("Null argument, please report this as a bug")  # unreachable

        return args, opt_args

    def parse_group_of_type(self, name: str, group_type: str | None, optional: bool) -> Any:
        """A group when the mode is changing."""
        if group_type == "size":
            return self.parse_size_group(optional)
        if group_type == "url":
            return self.parse_url_group(optional)
        if group_type in ("math", "text"):
            return self.parse_argument_group(optional, group_type)
        if group_type == "hbox":
            # The hbox argument type wraps the argument in the equivalent of \hbox, which is
            # like \text but switches to \textstyle size.
            group = self.parse_argument_group(optional, "text")
            return (
                Node(type="styling", mode=group.mode, body=[group], scriptLevel="text") if group is not None else None
            )
        if group_type == "raw":
            token = self.parse_string_group("raw", optional)
            return Node(type="raw", mode="text", string=token.text) if token is not None else None
        if group_type == "primitive":
            if optional:
                raise ParseError("A primitive argument cannot be optional")
            group = self.parse_group(name)
            if group is None:
                raise ParseError("Expected group as " + name, self.fetch())
            return group
        if group_type in ("original", None):
            return self.parse_argument_group(optional)
        raise ParseError("Unknown group type as " + name, self.fetch())

    def consume_spaces(self) -> None:
        while True:
            ch = self.fetch().text
            # \ufe0e is the Unicode variation selector to suppress emoji. Ignore it.
            if ch in (" ", "\u00a0", "\ufe0e"):
                self.consume()
            else:
                break

    def parse_string_group(self, mode_name: str, optional: bool) -> Token | None:
        """The string formed by brace-enclosed tokens, plus some position information."""
        arg_token = self.gullet.scan_argument(optional)
        if arg_token is None:
            return None
        text = ""
        while True:
            next_token = self.fetch()
            if next_token.text == "EOF":
                break
            text += next_token.text
            self.consume()
        self.consume()  # consume the end of the argument
        arg_token.text = text
        return arg_token

    def parse_regex_group(self, regex: Any, mode_name: str) -> Token:
        """The largest sequence of tokens whose concatenated strings match ``regex``."""
        first_token = self.fetch()
        last_token = first_token
        text = ""
        while True:
            next_token = self.fetch()
            if next_token.text == "EOF" or not regex.test(text + next_token.text):
                break
            last_token = next_token
            text += last_token.text
            self.consume()
        if text == "":
            raise ParseError("Invalid " + mode_name + ": '" + first_token.text + "'", first_token)
        return first_token.range(last_token, text)

    def parse_size_group(self, optional: bool) -> Any:
        """A size specification, consisting of magnitude and unit."""
        is_blank = False
        # don't expand before parse_string_group
        self.gullet.consume_spaces()
        if not optional and self.gullet.future().text != "{":
            res = self.parse_regex_group(_SIZE_GROUP_REGEX, "size")
        else:
            res = self.parse_string_group("size", optional)
        if not res:
            return None
        if not optional and len(res.text) == 0:
            # Because we've tested for what is not optional, this block won't affect \kern or
            # \hspace. It captures the mandatory arguments to \genfrac and \above.
            res.text = "0pt"  # Enable \above{}
            is_blank = True  # This is here specifically for \genfrac
        match = _SIZE_REGEX.match(res.text)
        if not match:
            raise ParseError("Invalid size: '" + res.text + "'", res)
        data = Node(number=float(match[1] + match[2]), unit=match[3])
        if not valid_unit(data):
            raise ParseError("Invalid unit: '" + data.unit + "'", res)
        return Node(type="size", mode=self.mode, value=data, isBlank=is_blank)

    def parse_url_group(self, optional: bool) -> Any:
        """A URL, with ``%`` set as an active character, as in \\hyperref."""
        self.gullet.lexer.set_catcode("%", 13)  # active character
        self.gullet.lexer.set_catcode("~", 12)  # other character
        res = self.parse_string_group("url", optional)
        self.gullet.lexer.set_catcode("%", 14)  # comment character
        self.gullet.lexer.set_catcode("~", 13)  # active character
        if res is None:
            return None
        # The hyperref package allows a backslash alone in href but makes no valid link of it,
        # so keep those as they are.
        url = js_re(r"/\\([#$%&~_^{}])/g").replace(res.text, "$1")
        url = js_re(r"/{\u2044}/g").replace(res.text, "/")
        return Node(type="url", mode=self.mode, url=url)

    def parse_argument_group(self, optional: bool, mode: str | None = None) -> Any:
        """An argument in the given mode."""
        arg_token = self.gullet.scan_argument(optional)
        if arg_token is None:
            return None
        outer_mode = self.mode
        if mode:
            self.switch_mode(mode)

        self.gullet.begin_group()
        expression = self.parse_expression(False, "EOF")
        self.expect("EOF")  # expect the end of the argument
        self.gullet.end_group()
        result = Node(type="ordgroup", mode=self.mode, loc=arg_token.loc, body=expression)

        if mode:
            self.switch_mode(outer_mode)
        return result

    def parse_group(self, name: str, break_on_token_text: str | None = None) -> Any:
        """A single nucleus, a brace-enclosed expression, or an implicit group."""
        first_token = self.fetch()
        text = first_token.text
        if name == "argument to '\\left'":
            return self.parse_symbol()
        if text in ("{", "\\begingroup", "\\toggle"):
            self.consume()
            group_end = "}" if text == "{" else ("\\endgroup" if text == "\\begingroup" else "\\endtoggle")

            self.gullet.begin_group()
            expression = self.parse_expression(False, group_end)
            last_token = self.fetch()
            self.expect(group_end)  # Check that we got a matching closing brace
            self.gullet.end_group()
            result = Node(
                type="toggle" if last_token.text == "\\endtoggle" else "ordgroup",
                mode=self.mode,
                loc=SourceLocation.range(first_token, last_token),
                body=expression,
                # A group formed by \begingroup...\endgroup is a semi-simple group, which
                # doesn't affect spacing in math mode.
                semisimple=True if text == "\\begingroup" else None,
            )
        else:
            # If there exists a function with this name, parse the function.
            # Otherwise, just return a nucleus.
            result = self.parse_function(break_on_token_text, name) or self.parse_symbol()
            if result is None and text[0:1] == "\\" and text not in TABLES.implicitCommands:
                if self.settings.throw_on_error:
                    raise ParseError("Unsupported function name: " + text, first_token)
                # For dynamically rendered math it is better to show the unsupported command in
                # red than to panic for every partially written expression.
                result = self.format_unsupported_cmd(text)
                self.consume()
        return result

    def form_ligatures(self, group: list) -> None:
        """Combine characters such as ``--``, ``---``, ``` `` ``` and ``''`` in text mode."""
        n = len(group) - 1
        i = 0
        while i < n:
            a = group[i]
            v = a.text
            if v == "-" and group[i + 1].text == "-":
                if i + 1 < n and group[i + 2].text == "-":
                    group[i : i + 3] = [
                        Node(
                            type="textord",
                            mode="text",
                            loc=SourceLocation.range(a, group[i + 2]),
                            text="---",
                        )
                    ]
                    n -= 2
                else:
                    group[i : i + 2] = [
                        Node(
                            type="textord",
                            mode="text",
                            loc=SourceLocation.range(a, group[i + 1]),
                            text="--",
                        )
                    ]
                    n -= 1
            if (v == "'" or v == "`") and group[i + 1].text == v:
                group[i : i + 2] = [
                    Node(type="textord", mode="text", loc=SourceLocation.range(a, group[i + 1]), text=v + v)
                ]
                n -= 1
            i += 1

    def parse_symbol(self) -> Any:
        """A single symbol, including an accented one, or a special function such as \\verb."""
        nucleus = self.fetch()
        text = nucleus.text

        if _VERB_REGEX.test(text):
            self.consume()
            arg = text[5:]
            star = arg[0:1] == "*"
            if star:
                arg = arg[1:]
            # The lexer's tokenRegex always gives matching first and last characters.
            if len(arg) < 2 or arg[0:1] != arg[-1:]:
                raise ParseError(
                    "\\verb assertion failed --\n                    please report what input caused this bug"
                )
            arg = arg[1:-1]  # remove first and last char
            return Node(type="verb", mode="text", body=arg, star=star)

        # At this point we should have a symbol, possibly with accents. First expand any
        # accented base symbol according to unicodeSymbols.
        unicode_symbols = TABLES.unicodeSymbols
        if text[0:1] in unicode_symbols and self.mode == "math" and not symbols()[self.mode].get(text[0:1]):
            # This behavior is not strict (XeTeX-compatible) in math mode.
            if self.settings.strict and self.mode == "math":
                raise ParseError(f'Accented Unicode text character "{text[0]}" used in math mode', nucleus)
            text = unicode_symbols[text[0]] + text[1:]
        # Strip off any combining characters
        match = COMBINING_DIACRITICAL_MARKS_END.match(text) if self.mode == "math" else None
        if match:
            text = text[: match.start()]
            if text == "i":
                text = "\u0131"  # dotless i, in math and text mode
            elif text == "j":
                text = "\u0237"  # dotless j, in math and text mode
        # Recognize base symbol
        symbol = None
        entry = symbols()[self.mode].get(text)
        if entry:
            group = entry["group"]
            if group == "bin" and (self.prev_atom_type in TABLES.binLeftCancellers or self.prev_atom_type == ""):
                group = "open"  # Change from a binary operator to a unary (prefix) operator
            loc = SourceLocation.range(nucleus)
            if group in TABLES.ATOMS:
                family = group
                s = Node(type="atom", mode=self.mode, family=family, loc=loc, text=text)
                if (family == "rel" or family == "bin") and self.prev_atom_type == "text":
                    if _TEXT_REGEX.test(loc.lexer.input[loc.end :]):
                        s.needsSpacing = True  # Fix a MathML bug.
            else:
                ascii_from_script = TABLES.asciiFromScript
                if ascii_from_script.get(text):
                    # Unicode 14 disambiguates chancery from roundhand.
                    self.consume()
                    next_code = ord(self.fetch().text[0]) if self.fetch().text else None
                    # mathcal is Temml default. Use mathscript if called for.
                    font = "mathscr" if next_code == 0xFE01 else "mathcal"
                    if next_code in (0xFE00, 0xFE01):
                        self.consume()
                    return Node(
                        type="font",
                        mode="math",
                        font=font,
                        body=Node(type="mathord", mode="math", loc=loc, text=ascii_from_script[text]),
                    )
                # Default ord character. No disambiguation necessary.
                s = Node(type=group, mode=self.mode, loc=loc, text=text)
            symbol = s
        elif ord(text[0]) >= 0x80 or COMBINING_DIACRITICAL_MARKS_END.match(text):
            # no symbol for e.g. ^
            if self.settings.strict and self.mode == "math":
                raise ParseError(f'Unicode text character "{text[0]}" used in math mode', nucleus)
            # All nonmathematical Unicode characters are rendered as if they are in text mode,
            # because that's what it takes to render them in LaTeX.
            symbol = Node(type="textord", mode="text", loc=SourceLocation.range(nucleus), text=text)
        else:
            return None  # EOF, ^, _, {, }, etc.
        self.consume()
        # Transform combining characters into accents
        if match:
            unicode_accents = TABLES.unicodeAccents
            for accent in match[0]:
                if accent not in unicode_accents:
                    raise ParseError(f"Unknown accent ' {accent}'", nucleus)
                command = unicode_accents[accent].get(self.mode) or unicode_accents[accent].get("text")
                if not command:
                    raise ParseError(f"Accent {accent} unsupported in {self.mode} mode", nucleus)
                symbol = Node(
                    type="accent",
                    mode=self.mode,
                    loc=SourceLocation.range(nucleus),
                    label=command,
                    isStretchy=False,
                    base=symbol,
                )
        return symbol
