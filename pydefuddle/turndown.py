"""Port of turndown 7.2.5, the HTML to Markdown engine that upstream Defuddle uses.

Only the options that Defuddle sets are ported: ATX headings, fenced code, inlined links and
``preformattedCode``.

turndown is MIT licensed, copyright (c) 2017 Dom Christie. ``_collapse_whitespace`` is adapted
from collapse-whitespace, MIT licensed, copyright (c) 2014 Luc Thevenard.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from pydefuddle._js import js_re, trim
from pydefuddle.dom import Element, Node, Text, parse_document

BLOCK_ELEMENTS = frozenset(
    "ADDRESS ARTICLE ASIDE AUDIO BLOCKQUOTE BODY CANVAS CENTER DD DIR DIV DL DT FIELDSET FIGCAPTION FIGURE "
    "FOOTER FORM FRAMESET H1 H2 H3 H4 H5 H6 HEADER HGROUP HR HTML ISINDEX LI MAIN MENU NAV NOFRAMES "
    "NOSCRIPT OL OUTPUT P PRE SECTION TABLE TBODY TD TFOOT TH THEAD TR UL".split()
)
_VOID_ELEMENTS = frozenset(
    "AREA BASE BR COL COMMAND EMBED HR IMG INPUT KEYGEN LINK META PARAM SOURCE TRACK WBR".split()
)
_MEANINGFUL_WHEN_BLANK = frozenset("A TABLE THEAD TBODY TFOOT TH TD IFRAME SCRIPT AUDIO VIDEO".split())
_NEVER_BLANK = _VOID_ELEMENTS | _MEANINGFUL_WHEN_BLANK

_ESCAPES = [
    (js_re(r"/\\/g"), r"\\"),
    (js_re(r"/\*/g"), r"\*"),
    (js_re(r"/^-/g"), r"\-"),
    (js_re(r"/^\+ /g"), r"\+ "),
    (js_re(r"/^(=+)/g"), r"\$1"),
    (js_re(r"/^(#{1,6}) /g"), r"\$1 "),
    (js_re(r"/`/g"), r"\`"),
    (js_re(r"/^~~~/g"), r"\~~~"),
    (js_re(r"/\[/g"), r"\["),
    (js_re(r"/\]/g"), r"\]"),
    (js_re(r"/^>/g"), r"\>"),
    (js_re(r"/_/g"), r"\_"),
    (js_re(r"/^(\d+)\. /g"), r"$1\. "),
]

Replacement = Callable[[str, Element], str]
Filter = str | tuple[str, ...] | Callable[[Element], bool]


@dataclass(slots=True)
class _Frame:
    """An element whose children are being converted."""

    element: Element
    next_child: Node | None
    is_code: bool
    replacement: Replacement
    leading: str = ""
    trailing: str = ""
    output: str = ""


@dataclass(slots=True)
class _Rule:
    filter: Filter
    replacement: Replacement

    def matches(self, node: Element) -> bool:
        if isinstance(self.filter, str):
            return self.filter == node.node_name.lower()
        if isinstance(self.filter, tuple):
            return node.node_name.lower() in self.filter
        return self.filter(node)


def is_block(node: Node) -> bool:
    return node.node_name in BLOCK_ELEMENTS


def escape(text: str) -> str:
    for pattern, replacement in _ESCAPES:
        text = pattern.replace(text, replacement)
    return text


def _blockquote(content: str, node: Element) -> str:
    quoted = _LINE_START.replace(content.strip("\n"), "> ")
    return f"\n\n{quoted}\n\n"


_LINE_START = js_re(r"/^/gm")
_LINE_BREAKS = js_re(r"/\r?\n|\r/g")
_CODE_NEEDS_SPACE = js_re(r"/^`|^ .*?[^ ].* $|`$/")
_BACKTICKS = js_re(r"/`+/gm")


def _is_inline_code(node: Element) -> bool:
    if node.node_name != "CODE":
        return False
    has_siblings = node.previous_sibling is not None or node.next_sibling is not None
    return has_siblings or node.parent_node is None or node.parent_node.node_name != "PRE"


def _inline_code(content: str, node: Element) -> str:
    if not content:
        return ""
    content = _LINE_BREAKS.replace(content, " ")
    extra_space = " " if _CODE_NEEDS_SPACE.test(content) else ""
    delimiter = "`"
    runs = _BACKTICKS.match_all(content)
    while delimiter in runs:
        delimiter += "`"
    return f"{delimiter}{extra_space}{content}{extra_space}{delimiter}"


def _delimited(delimiter: str) -> Replacement:
    return lambda content, node: f"{delimiter}{content}{delimiter}" if trim(content) else ""


# turndown's own list, link, image and fenced code rules are absent: Defuddle's always win.
_DEFAULT_RULES = [
    _Rule("p", lambda content, node: f"\n\n{content}\n\n"),
    _Rule("br", lambda content, node: "  \n"),
    _Rule(
        ("h1", "h2", "h3", "h4", "h5", "h6"),
        lambda content, node: f"\n\n{'#' * int(node.node_name[1])} {content}\n\n",
    ),
    _Rule("blockquote", _blockquote),
    _Rule("hr", lambda content, node: "\n\n---\n\n"),
    _Rule(("em", "i"), _delimited("*")),
    _Rule(("strong", "b"), _delimited("**")),
    _Rule(_is_inline_code, _inline_code),
]


def _default_replacement(content: str, node: Element) -> str:
    return f"\n\n{content}\n\n" if is_block(node) else content


def _blank_replacement(content: str, node: Element) -> str:
    return "\n\n" if is_block(node) else ""


@dataclass
class TurndownService:
    keep_replacement: Replacement
    escape: Callable[[str], str] = escape
    _rules: list[_Rule] = field(default_factory=lambda: list(_DEFAULT_RULES))
    _keep: frozenset[str] = frozenset()
    _remove: frozenset[str] = frozenset()

    def add_rule(self, filter_: Filter, replacement: Replacement) -> None:
        """Add a rule. Later rules win over earlier ones."""
        self._rules.insert(0, _Rule(filter_, replacement))

    def keep(self, *names: str) -> None:
        self._keep |= set(names)

    def remove(self, *names: str) -> None:
        self._remove |= set(names)

    def turndown(self, html: str) -> str:
        if html == "":
            return ""
        document = parse_document(f'<x-turndown id="turndown-root">{html}</x-turndown>')
        root = document.get_element_by_id("turndown-root")
        assert root is not None
        _collapse_whitespace(root)
        return _TRAILING_SPACE.replace(self._process(root).lstrip("\t\r\n"), "")

    def _replacement_for(self, node: Element, blank: bool) -> Replacement:
        if blank:
            return _blank_replacement
        for rule in self._rules:
            if rule.matches(node):
                return rule.replacement
        name = node.node_name.lower()
        if name in self._keep:
            return self.keep_replacement
        if name in self._remove:
            return lambda content, node: ""
        return _default_replacement

    def _process(self, root: Element) -> str:
        # An explicit stack, because real pages nest deeper than Python's recursion limit.
        stack = [_Frame(root, root.first_child, False, lambda content, node: content)]
        while True:
            frame = stack[-1]
            child = frame.next_child
            if child is None:
                stack.pop()
                content = frame.output
                if frame.leading or frame.trailing:
                    content = trim(content)
                result = frame.leading + frame.replacement(content, frame.element) + frame.trailing
                if not stack:
                    return result
                stack[-1].output = _join(stack[-1].output, result)
                continue
            frame.next_child = child.next_sibling
            if isinstance(child, Text):
                text = child.data if frame.is_code else self.escape(child.data)
                frame.output = _join(frame.output, text)
            elif isinstance(child, Element):
                is_code = child.node_name == "CODE" or frame.is_code
                text = child.text_content
                leading, trailing = _flanking_whitespace(child, text, is_code)
                replacement = self._replacement_for(child, _is_blank(child, text))
                stack.append(_Frame(child, child.first_child, is_code, replacement, leading, trailing))


_TRAILING_SPACE = js_re(r"/[\t\r\n\s]+$/")


def _join(output: str, replacement: str) -> str:
    s1 = output.rstrip("\n")
    s2 = replacement.lstrip("\n")
    newlines = max(len(output) - len(s1), len(replacement) - len(s2))
    return s1 + "\n" * min(newlines, 2) + s2


def _is_blank(node: Element, text: str) -> bool:
    return (
        node.node_name not in _NEVER_BLANK
        and not trim(text)
        and not any(n.node_name in _NEVER_BLANK for n in node.descendants())
    )


_ASCII_SPACE = " \t\r\n"


def _flanking_whitespace(node: Element, text: str, is_code: bool) -> tuple[str, str]:
    if is_block(node) or is_code:
        return "", ""
    body = trim(text)
    if body:
        start = text.index(body)
        leading, trailing = text[:start], text[start + len(body) :]
    else:
        leading, trailing = text, ""
    if leading[:1] and leading[0] in _ASCII_SPACE and _is_flanked_by_space(node.previous_sibling, -1):
        leading = leading.lstrip(_ASCII_SPACE)
    if trailing[-1:] and trailing[-1] in _ASCII_SPACE and _is_flanked_by_space(node.next_sibling, 0):
        trailing = trailing.rstrip(_ASCII_SPACE)
    return leading, trailing


def _is_flanked_by_space(sibling: Node | None, edge: int) -> bool:
    if isinstance(sibling, Text):
        text = sibling.data
    elif isinstance(sibling, Element) and sibling.node_name != "CODE" and not is_block(sibling):
        text = sibling.text_content
    else:
        return False
    return bool(text) and text[edge] == " "


_ASCII_SPACES = js_re(r"/[ \r\n\t]+/g")


def _collapse_whitespace(element: Element) -> None:
    def is_pre(node: Node) -> bool:
        return node.node_name in ("PRE", "CODE")

    def following(prev: Node | None, current: Node) -> Node | None:
        if (prev is not None and prev.parent_node is current) or is_pre(current):
            return current.next_sibling or current.parent_node
        return current.first_child or current.next_sibling or current.parent_node

    def remove(node: Node) -> Node | None:
        after = node.next_sibling or node.parent_node
        node.remove()
        return after

    if element.first_child is None:
        return
    prev_text: Text | None = None
    keep_leading = False
    prev: Node | None = None
    node = following(prev, element)
    while node is not None and node is not element:
        if isinstance(node, Text):
            text = _ASCII_SPACES.replace(node.data, " ")
            if (prev_text is None or prev_text.data.endswith(" ")) and not keep_leading and text.startswith(" "):
                text = text[1:]
            if not text:
                node = remove(node)
                continue
            node.data = text
            prev_text = node
        elif isinstance(node, Element):
            if is_block(node) or node.node_name == "BR":
                if prev_text is not None:
                    prev_text.data = prev_text.data.removesuffix(" ")
                prev_text = None
                keep_leading = False
            elif node.node_name in _VOID_ELEMENTS or is_pre(node):
                prev_text = None
                keep_leading = True
            elif prev_text is not None:
                keep_leading = False
        else:
            node = remove(node)
            continue
        after = following(prev, node)
        prev = node
        node = after
    if prev_text is not None:
        prev_text.data = prev_text.data.removesuffix(" ")
        if not prev_text.data:
            prev_text.remove()
