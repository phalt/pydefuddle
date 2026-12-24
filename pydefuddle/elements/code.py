"""Port of upstream ``src/elements/code.ts``."""

from __future__ import annotations

from pydefuddle._js import WHITESPACE, js_re, trim
from pydefuddle.dom import Document, Element, Node, Text
from pydefuddle.elements._rule import ElementRule
from pydefuddle.utils import count_words

_HIGHLIGHTER_PATTERNS = [
    js_re(r"/^language-(\w+)$/"),
    js_re(r"/^lang-(\w+)$/"),
    js_re(r"/^(\w+)-code$/"),
    js_re(r"/^code-(\w+)$/"),
    js_re(r"/^syntax-(\w+)$/"),
    js_re(r"/^code-snippet__(\w+)$/"),
    js_re(r"/^highlight-(\w+)$/"),
    js_re(r"/^(\w+)-snippet$/"),
    js_re(r"/(?:^|\s)(?:language|lang|brush|syntax)-(\w+)(?:\s|$)/i"),
]

_CODE_LANGUAGES = frozenset(
    """
    abap actionscript ada adoc agda antlr4 applescript arduino armasm asciidoc aspnet atom bash batch c clojure
    cmake cobol coffeescript cpp c++ crystal csharp cs dart django dockerfile dotnet elixir elm erlang fortran
    fsharp gdscript gitignore glsl golang gradle graphql groovy haskell hs haxe hlsl html idris java javascript
    js jsx jsdoc json jsonp julia kotlin latex lean lean4 lisp elisp livescript lua makefile markdown md markup
    masm mathml matlab mongodb mysql nasm nginx nim nix objc ocaml pascal perl php postgresql powershell prolog
    puppet python regex rss ruby rb rust scala scheme shell sh solidity sparql sql ssml svg swift tcl terraform
    tex toml typescript ts tsx unrealscript verilog vhdl webassembly wasm xml yaml yml zig
    """.split()
)

_CODE_BLOCK_SELECTOR = ", ".join(
    [
        "pre",
        # Syntax highlighter containers
        'div[class*="prismjs"]',
        ".syntaxhighlighter",
        ".highlight",
        ".highlight-source",
        ".wp-block-syntaxhighlighter-code",
        ".wp-block-code",
        'div[class*="language-"]',
        # JetBrains Writerside
        ".code-block[data-lang]",
        # Verso, the Lean documentation tool
        "code.hl.block",
    ]
)
_HAS_LINES = "[data-line], .line"
_LINE = 'div[class*="line"], span[class*="line"], .ec-line, [data-line-number], [data-line]'
# Tooltips from Verso, which repeat types and messages.
_TOOLTIP = ".hover-info, .hover-container"
# Line numbers from Chroma, Pygments, react-syntax-highlighter and Rouge.
_GUTTER = "span.lnt, span.lineno, .react-syntax-highlighter-line-number, .rouge-gutter"
_LINE_CODE = '.code:not(.token), .content:not(.token), [class*="code-"], [class*="content-"]'
_LINE_NUMBER = '.line-number, .gutter, [class*="line-number"], [class*="gutter"]'
_CONTENT = "pre, code, img, svg, table, h1, h2, h3, h4, h5, h6, p, blockquote, ul, ol, hr"

_DIGITS = js_re(r"/^\d+$/")
_BLANK_LINES = js_re(r"/\n{3,}/g")


def _remove_chrome(el: Element) -> None:
    """Remove copy buttons, then the header labels that are left."""
    for button in el.query_selector_all('button, [class*="codeblock-button"]'):
        button.remove()

    for header in el.query_selector_all(
        '[class*="header"], [class*="toolbar"], [class*="titlebar"], [class*="title-bar"]'
    ):
        if header.tag_name not in ("DIV", "SPAN"):
            continue
        line = header.closest(_HAS_LINES)
        if line and el.contains(line):
            continue
        if header.query_selector("[data-line], .line, pre"):
            continue
        if count_words(trim(header.text_content)) <= 5:
            header.remove()


def _get_code_language(el: Element) -> str:
    declared = el.get_attribute("data-lang") or el.get_attribute("data-language") or el.get_attribute("language")
    if declared:
        return declared.lower()

    class_names = [name.lower() for name in el.class_list]

    if "syntaxhighlighter" in el.class_list:
        others = (name for name in el.class_list if name not in ("syntaxhighlighter", "nogutter"))
        name = next(others, "").lower()
        if name in _CODE_LANGUAGES:
            return name

    for name in class_names:
        for pattern in _HIGHLIGHTER_PATTERNS:
            m = pattern.match(name)
            if m and m[1] in _CODE_LANGUAGES:
                return m[1]

    return next((name for name in class_names if name in _CODE_LANGUAGES), "")


def _find_language(el: Element, cm_content: Element | None) -> str:
    language = _get_code_language(el)
    if not language:
        # In Chroma's table layout the first <code> holds line numbers and has no language.
        code = el.query_selector('code[data-lang], code[class*="language-"]') or el.query_selector("code")
        if code:
            language = _get_code_language(code)

    ancestor = el.parent_element
    while ancestor and not language:
        language = _get_code_language(ancestor)
        ancestor = ancestor.parent_element

    # CodeMirror blocks, such as ChatGPT's, name the language only in the header text.
    if cm_content and not language:
        for div in el.query_selector_all("div"):
            if div.contains(cm_content):
                continue
            text = trim(div.text_content).lower()
            if text in _CODE_LANGUAGES:
                return text
    return language


def _extract_wordpress_content(el: Element) -> str:
    container = el.query_selector(".syntaxhighlighter table .code .container")
    lines = container.children if container else el.query_selector_all(".code .line")

    def code_text(code: Element) -> str:
        text = code.text_content
        return " " * len(text) if container and "spaces" in code.class_list else text

    return "\n".join(
        "".join(code_text(code) for code in line.query_selector_all("code")) or line.text_content for line in lines
    )


class _StructuredText:
    """Extracts code from highlighter markup, with one line of text per code line."""

    def __init__(self) -> None:
        # Whitespace between table rows must not scan the whole table again for each row.
        self._parent_has_lines: dict[Element, bool] = {}

    def extract(self, root: Node) -> str:
        # An explicit stack, because the markup can nest deeper than the recursion limit.
        # Each frame holds the nodes still to visit, the text so far, and whether it is a code line.
        result: list[str] = []
        stack: list[tuple[list[Node], list[str], bool]] = [([root], result, False)]
        while stack:
            pending, parts, is_line = stack[-1]
            if pending:
                expanded = self._expand(pending.pop())
                if isinstance(expanded, str):
                    parts.append(expanded)
                else:
                    children, child_is_line = expanded
                    stack.append((children[::-1], [], child_is_line))
                continue
            stack.pop()
            if stack:
                text = "".join(parts)
                stack[-1][1].append(_as_line(text) if is_line else text)
        return "".join(result)

    def _expand(self, node: Node) -> str | tuple[list[Node], bool]:
        """The text of ``node``, or the nodes that make it up and whether they form a code line."""
        if isinstance(node, Text):
            return "" if self._is_line_separator(node) else node.data
        if not isinstance(node, Element):
            return ""
        tag = node.tag_name
        if tag in ("BUTTON", "STYLE") or node.matches(_TOOLTIP):
            return ""
        if tag == "BR":
            # A code line already ends with a newline.
            previous = node.previous_element_sibling
            return "" if previous and previous.matches(_LINE) else "\n"
        if node.matches(_GUTTER):
            return ""

        # A row with the line number in the first child and the code in the second.
        if tag in ("DIV", "SPAN") and node.child_element_count == 2:
            number, code = node.children
            if _DIGITS.test(trim(number.text_content)):
                return [code], True

        if node.matches(_LINE):
            container = node.query_selector(_LINE_CODE)
            if container:
                return _as_line(container.text_content)
            line_number = node.query_selector(_LINE_NUMBER)
            if line_number:
                return [child for child in node.child_nodes if not line_number.contains(child)], True
            return _as_line(node.text_content)

        return node.child_nodes, False

    def _is_line_separator(self, text: Text) -> bool:
        parent = text.parent_element
        if parent is None or trim(text.data):
            return False
        if parent not in self._parent_has_lines:
            self._parent_has_lines[parent] = parent.query_selector(_HAS_LINES) is not None
        return self._parent_has_lines[parent]


def _as_line(text: str) -> str:
    return text.removesuffix("\n") + "\n"


def _find_code_pre(el: Element) -> Element | None:
    """The ``<pre>`` that holds the code, not the one that holds the line numbers."""
    pres = el.query_selector_all("pre")
    for pre in pres:
        if pre.query_selector('code[data-lang], code[class*="language-"], .line, [data-line]'):
            return pre
    for pre in pres:
        if pre.query_selector("span[class]") and "lineno" not in pre.class_list:
            return pre
    return None


def _extract_code(el: Element, cm_content: Element | None) -> str:
    if el.matches(".syntaxhighlighter, .wp-block-syntaxhighlighter-code"):
        text = _extract_wordpress_content(el)
        if text:
            return text
    target = cm_content or el
    if target is el and el.tag_name not in ("PRE", "CODE"):
        target = _find_code_pre(el) or el
    return _StructuredText().extract(target)


def _clean_verso(text: str) -> str:
    # Keep trailing newlines, so the gaps between sections survive when blocks are merged.
    return text.strip(" \t").replace("\t", "    ").replace("\u00a0", " ").lstrip("\n")


def _clean(text: str) -> str:
    text = text.replace("\t", "    ").replace("\u00a0", " ")
    lines = text.split("\n")
    indent = min((len(line) - len(line.lstrip(WHITESPACE)) for line in lines if trim(line)), default=0)
    text = "\n".join(line[indent:] for line in lines)
    return _BLANK_LINES.replace(trim(text), "\n\n")


def _remove_label_siblings(el: Element) -> None:
    """Remove file names and button labels next to the block, up to three wrappers up."""
    ancestor = el
    for _ in range(3):
        container = ancestor.parent_element
        if container is None or container.tag_name == "BODY":
            return
        # With many children, it is the main content and not a wrapper.
        if container.child_element_count > 5:
            return
        # Inside a callout the siblings are the callout's title and content.
        if container.closest("[data-callout]"):
            return
        for sibling in container.children:
            if sibling.contains(el) or sibling.tag_name not in ("DIV", "SPAN"):
                continue
            if count_words(trim(sibling.text_content)) <= 5 and not sibling.query_selector(_CONTENT):
                sibling.remove()
        ancestor = container


def _transform_code_block(el: Element, doc: Document) -> Element:
    _remove_chrome(el)
    cm_content = el.query_selector(".cm-content")
    language = _find_language(el, cm_content)
    text = _extract_code(el, cm_content)
    text = _clean_verso(text) if el.matches("code.hl.block") else _clean(text)
    _remove_label_siblings(el)

    pre = doc.create_element("pre")
    if el.matches("code.hl.block, pre.hl.lean.lean-output"):
        pre.set_attribute("data-verso-code", "true")
    code = doc.create_element("code")
    if language:
        code.set_attribute("data-lang", language)
        code.set_attribute("class", f"language-{language}")
    code.text_content = text
    pre.append_child(code)
    return pre


code_block_rules = [ElementRule(_CODE_BLOCK_SELECTOR, "pre", _transform_code_block)]
