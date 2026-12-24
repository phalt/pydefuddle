"""Convert cleaned HTML to Markdown. Port of upstream ``src/markdown.ts``."""

from __future__ import annotations

import math
import re
import unicodedata

from pydefuddle._js import decode_uri_component, encode_uri_component, js_re, trim
from pydefuddle.dom import MATHML_NS, Element, Node, Text
from pydefuddle.mathml_to_latex import convert as mathml_to_latex
from pydefuddle.turndown import TurndownService
from pydefuddle.turndown import escape as escape_markdown
from pydefuddle.utils.code_fences import fenced_lines, transform_outside_code_fences
from pydefuddle.utils.dom import escape_html, is_dangerous_url, is_direct_table_child, strip_unsafe_elements

# Inline math opens with $ before a non-space and closes with $ after one, not before a digit,
# so `$10<br>Children $5` isn't math.
_LIST_MARKER = js_re(r"/^\s*(?:[-*+]|\d+[.)])\s/")
_CELL_ONE_LINE = js_re(r"/```[\s\S]*?```|\$\$[\s\S]*?\$\$|\$(?=\S)(?:[^$]*?\S)?\$(?!\d)/g")
_WIDTH_DESCRIPTOR = js_re(r"/^(\d+)w,?$/")
_DENSITY_DESCRIPTOR = js_re(r"/^\d+(?:\.\d+)?x,?$/")
_LEADING_COMMA = js_re(r"/^,\s*/")
_SPACES = js_re(r"/\s+/")
_LINE_JOIN = js_re(r"/\s*\n\s*/g")

_MATHML_NAMES = frozenset(
    "annotation maction math menclose merror mfenced mfrac mi mmultiscripts mn mo mover mpadded mphantom "
    "mprescripts mroot mrow ms mspace msqrt mstyle msub msubsup msup mtable mtd mtext mtr munder munderover "
    "none semantics".split()
)
# Elements whose structure flat rendered text can't represent, so the MathML is converted instead.
_COMPLEX_MATHML_NAMES = frozenset(
    "menclose mfrac mmultiscripts mover mroot msqrt msub msubsup msup mtable mtd mtr munder munderover".split()
)

_ENTITY_LIKE = js_re(r"/&(?=#\d+;|#x[\da-f]+;|[a-z][\da-z]*;)/gi")
_LINK_UNSAFE = js_re(r"/[<>\u0000-\u001f\u007f]/g")
_PARENS = js_re(r"/([()])/g")
_NEWLINES = js_re(r"/[\r\n]+/g")
_BACKTICKS = js_re(r"/`+/g")


def _escape_entity_like(value: str) -> str:
    return _ENTITY_LIKE.replace(value, "&amp;")


def _format_link_destination(href: str) -> str:
    if is_dangerous_url(href):
        return ""
    href = _escape_entity_like(href).replace("\\", "\\\\")
    href = _LINK_UNSAFE.replace(href, lambda m: encode_uri_component(m[0]))
    if _SPACES.test(href):
        return f"<{href}>"
    return _PARENS.replace(href, r"\$1")


def _format_link_title(title: str | None) -> str:
    if not title:
        return ""
    escaped = escape_html(_NEWLINES.replace(title, " ")).replace("\\", "\\\\")
    return f' "{escaped}"'


def _format_footnote_id(id_: str) -> str:
    def encode(m: re.Match[str]) -> str:
        units = m[0].encode("utf-16-be", "surrogatepass")
        return "".join(f"%{units[i] << 8 | units[i + 1]:04x}" for i in range(0, len(units), 2))

    return re.sub(r"[^a-z0-9_-]", encode, id_.lower())


def _decode_fragment(fragment: str) -> str:
    try:
        return decode_uri_component(fragment)
    except ValueError:
        return fragment


def _longest_backtick_run(code: str) -> int:
    return max(map(len, _BACKTICKS.match_all(code)), default=0)


def _format_fenced_code(code: str, language: str = "") -> str:
    code = trim(code)
    language = _SPACES.split(trim(language))[0].replace("`", "")
    # Table cells flatten fences into code spans, so count every backtick run.
    fence = "`" * max(3, _longest_backtick_run(code) + 1)
    return f"\n{fence}{language}\n{code}\n{fence}\n"


def _format_code_span(code: str) -> str:
    text = trim(_LINE_JOIN.replace(code, " "))
    fence = "`" * (_longest_backtick_run(text) + 1)
    return f"{fence} {text} {fence}"


_LITERAL_MATH_COMMAND = js_re(
    r"/\\(?:text[a-z]*|mbox|hbox|vbox|verb|url|href|operatorname|tag|label|ref|eqref)(?![a-z])/i"
)
# Markdown without math support still parses HTML and links inside $...$.
_BLOCK_MATH_TAG = js_re(r"/<(?=[!?/]|[a-z][a-z0-9-]*(?:[\s/>]|$)|[a-z][a-z0-9+.-]*:)/gi")
_INLINE_MATH_TAG = js_re(r"/<(?=[!?/]|[a-z][a-z0-9-]*[\s/>]|[a-z][a-z0-9+.-]*:)/gi")
_BLANK_LINES = js_re(r"/\n\s*\n/g")
_MATH_LINK = js_re(r"/\](?=[(:[])/g")


def _format_math(latex: str, block: bool) -> str:
    safe = _BLANK_LINES.replace(latex, "\n")
    safe = (_BLOCK_MATH_TAG if block else _INLINE_MATH_TAG).replace(safe, "< ")
    safe = _MATH_LINK.replace(safe, "] ")
    # Preserve significant spaces in text and literal arguments.
    if safe != latex and _LITERAL_MATH_COMMAND.test(latex):
        return f"\n{_format_fenced_code(latex)}\n" if block else _format_code_span(latex)
    return f"\n$$\n{safe}\n$$\n" if block else f"${safe}$"


def _format_embed(url: str) -> str:
    return f"\n![]({_format_link_destination(url)})\n"


def _best_image_src(node: Element) -> str:
    srcset = node.get_attribute("srcset")
    if srcset:
        best_url = ""
        best_width = 0
        # Split on whitespace and not on commas, because CDN image URLs can contain commas
        # (for example `w_424,c_limit,f_webp`). The tokens before a descriptor form the URL.
        url_parts: list[str] = []
        for token in _SPACES.split(trim(srcset)):
            width_match = _WIDTH_DESCRIPTOR.match(token)
            if width_match:
                width = int(width_match[1])
                if url_parts and width > best_width:
                    url = _LEADING_COMMA.replace(" ".join(url_parts), "")
                    if url and not is_dangerous_url(url):
                        best_width = width
                        best_url = url
                url_parts = []
            elif _DENSITY_DESCRIPTOR.test(token):
                url_parts = []
            else:
                url_parts.append(token)
        if best_url:
            return best_url
    return node.get_attribute("src") or ""


# A run of blockquote lines that hold only `>` markers and whitespace, including the hard
# break that turndown emits for a paragraph whose only content is a <br>.
_BLANK_QUOTE_LINE_RUN = js_re(r"/^([ \t]*>[ \t>]*)(?:\n[ \t]*>[ \t>]*)+$/gm")

_VOID_ELEMENTS = frozenset(
    "area base br col embed hr img input link meta param source track wbr".split(),
)
# Invalid CommonMark names expose the tag as Markdown text.
_HTML_TAG_NAME = js_re(r"/^[A-Za-z][A-Za-z0-9-]*$/")
_HTML_ATTRIBUTE_NAME = js_re(r"/^[A-Za-z_:][A-Za-z0-9_.:-]*$/")
# Replace raw-text elements so character references are decoded.
_RAW_TEXT_REPLACEMENTS = {"xmp": "pre", "plaintext": "pre"}
_HIDDEN_RAW_TEXT_ELEMENTS = frozenset(["noembed", "noframes"])
# Inline HTML still parses Markdown, and blank lines end HTML blocks.
_MARKDOWN_UNSAFE_CHARS = re.compile(r"[\n\r&<>\"'`\\\[\]]")


def _encode_markdown_unsafe(value: str) -> str:
    return _MARKDOWN_UNSAFE_CHARS.sub(lambda m: f"&#{ord(m[0])};", value)


def _serialize_inert_html(node: Node) -> str:
    if isinstance(node, Text):
        return _encode_markdown_unsafe(node.data)
    if not isinstance(node, Element):
        return ""
    if node.local_name.lower() in _HIDDEN_RAW_TEXT_ELEMENTS:
        return ""
    children = "".join(map(_serialize_inert_html, node.child_nodes))
    name = _RAW_TEXT_REPLACEMENTS.get(node.local_name.lower(), node.local_name)
    if not _HTML_TAG_NAME.test(name):
        return children
    attributes = "".join(
        f' {key}="{_encode_markdown_unsafe(value)}"'
        for key, value in node.attributes.items()
        if _HTML_ATTRIBUTE_NAME.test(key)
    )
    if name.lower() in _VOID_ELEMENTS:
        return f"<{name}{attributes}>"
    return f"<{name}{attributes}>{children}</{name}>"


def _sanitized_outer_html(element: Element) -> str:
    clone = element.clone_node(True)
    assert isinstance(clone, Element)
    return "" if strip_unsafe_elements(clone) else _serialize_inert_html(clone)


# Escape a "<" that opens an HTML tag, so renderers don't parse text such as "Monte<video>" as
# HTML. Autolinks such as <a@b.com> and <https://x> stay intact, as does "a < b".
_TAG_LIKE = js_re(r"/<(?=\/?[A-Za-z][A-Za-z0-9-]*(?:\s|\/?>))/g")
_OPEN_TAG_AT_END = js_re(r"/<(?=[^<>\s]*$)/")
_AUTOLINK = js_re(r"/<([^<>\s]+)>/g")


def _escape_text(text: str) -> str:
    escaped = escape_markdown(text)
    if "<" not in escaped:
        return escaped
    escaped = _TAG_LIKE.replace(escaped, r"\<")
    # A tag or autolink can span adjacent text nodes.
    escaped = _OPEN_TAG_AT_END.replace(escaped, r"\<")
    return _AUTOLINK.replace(escaped, lambda m: f"\\{m[0]}" if is_dangerous_url(m[1], False) else m[0])


def _escape_inline_text(value: str) -> str:
    return _escape_entity_like(escape_markdown(_NEWLINES.replace(value, " ")).replace("<", r"\<"))


def _keep_as_html(content: str, node: Element) -> str:
    html = _sanitized_outer_html(node)
    return f"\n\n{html}\n\n" if node.node_name == "AUDIO" else html


def _turndown(html: str) -> str:
    return _SERVICE.turndown(html)


# Tables

_CLEAN_TABLE_ATTRIBUTES = frozenset(
    "src href style align width height rowspan colspan bgcolor scope valign headers".split()
)


def _has_class(node: Element, *names: str) -> bool:
    classes = node.class_list
    return any(name in classes for name in names)


def _direct_children(table: Element, selector: str) -> list[Element]:
    return [el for el in table.query_selector_all(selector) if is_direct_table_child(el, table)]


def _table_rows(table: Element) -> list[Element]:
    """``table.rows``: header rows, then body rows, then footer rows."""
    order = {"THEAD": 0, "TFOOT": 2}
    rows = [
        tr
        for tr in _direct_children(table, "tr")
        if tr.parent_node is table
        or (tr.parent_node.node_name in ("THEAD", "TBODY", "TFOOT") and tr.parent_node.parent_node is table)
    ]
    return sorted(rows, key=lambda tr: order.get(tr.parent_node.node_name, 1))


def _clean_table_html(table: Element) -> str:
    clone = table.clone_node(True)
    assert isinstance(clone, Element)
    for el in [clone, *clone.query_selector_all("*")]:
        el.attributes = {k: v for k, v in el.attributes.items() if k in _CLEAN_TABLE_ATTRIBUTES}
    return "" if strip_unsafe_elements(clone) else _serialize_inert_html(clone)


def _cell_markdown(cell: Element) -> str:
    # A Markdown table row is one line, so a cell's lines join with <br>, except inside math
    # and code, which stay on one line.
    text = _CELL_ONE_LINE.replace(_turndown(cell.inner_html), lambda m: _LINE_JOIN.replace(m[0], " "))
    lines = [trim(line) for line in text.split("\n")]
    return "<br>".join(line for line in lines if line).replace("|", r"\|")


def _table(content: str, node: Element) -> str:
    if _has_class(node, "ltx_equation", "ltx_eqn_table", "numblk"):
        return _nested_equations(node)

    has_nested_tables = node.query_selector("table") is not None
    direct_cells = _direct_children(node, "td, th")
    caption_element = next((c for c in node.children if c.node_name == "CAPTION"), None)
    caption = trim(_turndown(caption_element.inner_html)) if caption_element else ""
    caption_prefix = f"{caption}\n\n" if caption else ""

    if has_nested_tables or len(direct_cells) <= 1:
        cell_counts = [sum(cell.parent_node is tr for cell in direct_cells) for tr in _direct_children(node, "tr")]
        is_single_column = len(set(cell_counts)) == 1 and cell_counts[0] <= 1
        # Layout tables position content and hold no data: a single column, or cells that embed
        # tables. Flatten them, so that each nested data table renders as its own table.
        if is_single_column or has_nested_tables:
            flat = _turndown("".join(cell.inner_html for cell in direct_cells))
            return f"\n\n{caption_prefix}{flat}\n\n"

    if any(c.has_attribute("colspan") or c.has_attribute("rowspan") for c in node.query_selector_all("td, th")):
        return f"\n\n{_clean_table_html(node)}\n\n"

    rows = [
        [_cell_markdown(cell) for cell in tr.children if cell.node_name in ("TD", "TH")] for tr in _table_rows(node)
    ]
    # Size every row to the widest one, because parsers drop cells beyond the separator row.
    column_count = max(map(len, rows), default=0)
    if column_count == 0:
        return content

    def format_row(cells: list[str]) -> str:
        return f"| {' | '.join(cells + [''] * (column_count - len(cells)))} |"

    lines = [format_row(rows[0]), format_row(["---"] * column_count), *map(format_row, rows[1:])]
    return f"\n\n{caption_prefix}{chr(10).join(lines)}\n\n"


# Lists


def _leading_checkbox(li: Element) -> Element | None:
    """The checkbox that starts a task list item, directly or inside its first paragraph."""
    parent = li
    for _ in range(2):
        first = next((c for c in parent.child_nodes if not (isinstance(c, Text) and not trim(c.data))), None)
        if not isinstance(first, Element):
            return None
        if first.node_name == "INPUT":
            return first if (first.get_attribute("type") or "").lower() == "checkbox" else None
        if first.node_name != "P":
            return None
        parent = first
    return None


def _list(content: str, node: Element) -> str:
    content = trim(content)
    # A list directly inside another list, not in an <li>.
    if node.parent_node is not None and node.parent_node.node_name in ("UL", "OL"):
        return "\n".join("\t" + line if line else line for line in content.split("\n")) + "\n"
    return f"\n{content}\n"


_INPUT_TAG = js_re(r"/<input[^>]*>/")


def _list_number(start: str | None, index: int) -> str:
    """``Number(start) + index - 1`` as JavaScript prints it."""
    if not start:
        return str(index)
    text = trim(start)
    try:
        if re.fullmatch(r"0[xX][0-9a-fA-F]+|0[oO][0-7]+|0[bB][01]+", text):
            value = float(int(text, 0))
        elif re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?", text, re.ASCII):
            value = float(text)
        else:
            value = float("nan") if text else 0.0
    except OverflowError:
        value = math.inf
    value += index - 1
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "Infinity" if value > 0 else "-Infinity"
    return str(int(value)) if value.is_integer() else repr(value)


def _list_item(content: str, node: Element) -> str:
    checkbox = _leading_checkbox(node)
    task_marker = ""
    if checkbox is not None:
        content = _INPUT_TAG.replace(content, "")
        task_marker = "[x] " if checkbox.has_attribute("checked") else "[ ] "

    lines = content.rstrip("\n").split("\n")
    in_fence = fenced_lines(lines)
    # Keep one blank line between the item's blocks, so that each stays its own block. A nested
    # list can follow its line directly, which keeps tight lists tight.
    out = []
    following = ""
    for i in range(len(lines) - 1, -1, -1):
        line = lines[i]
        if line or in_fence[i]:
            out.append(line if i == 0 else "\t" + line)
        elif i > 0 and lines[i - 1] and following and not _LIST_MARKER.test(following):
            out.append("")
        following = line or following
    content = "\n".join(reversed(out))

    prefix = "- "
    parent = node.parent_node
    if isinstance(parent, Element) and parent.node_name == "OL":
        index = next((i for i, child in enumerate(parent.children, 1) if child is node), 1)
        prefix = f"{_list_number(parent.get_attribute('start'), index)}. "

    tail = "\n" if node.next_sibling is not None and not content.endswith("\n") else ""
    return prefix + task_marker + trim(content) + tail


_ARXIV_ITEM_TAG = js_re(r"/^<span class=\"ltx_tag ltx_tag_item\">\d+\.<\/span>\s*/")


def _arxiv_enumerate(content: str, node: Element) -> str:
    items = [f"{i}. {_turndown(_ARXIV_ITEM_TAG.replace(li.inner_html, ''))}" for i, li in enumerate(node.children, 1)]
    return "\n\n" + "\n\n".join(items) + "\n\n"


# Images and embeds


def _image_link_href(img: Element, figure: Element) -> str:
    parent = img.parent_node
    while isinstance(parent, Element) and parent is not figure:
        if parent.node_name == "A":
            return parent.get_attribute("href") or ""
        parent = parent.parent_node
    return ""


def _is_inside_figcaption(node: Element, figure: Element) -> bool:
    ancestor = node.parent_node
    while ancestor is not None and ancestor is not figure:
        if ancestor.node_name == "FIGCAPTION":
            return True
        ancestor = ancestor.parent_node
    return False


def _figure(content: str, node: Element) -> str:
    # A gallery's own figures convert one by one.
    if node.query_selector("figure"):
        return content
    images = node.query_selector_all("img")
    if not images:
        return content
    # Paragraphs outside the caption mean the figure wraps content and isn't an image figure.
    if any(not _is_inside_figcaption(p, node) for p in node.query_selector_all("p")):
        return content

    parts = []
    for img in images:
        alt = _escape_inline_text(img.get_attribute("alt") or "")
        src = _format_link_destination(_best_image_src(img))
        href = _image_link_href(img, node)
        if not src:
            parts.append(alt)
        elif href:
            parts.append(f"[![{alt}]({src})]({_format_link_destination(href)})")
        else:
            parts.append(f"![{alt}]({src})")

    caption = ""
    figcaption = node.query_selector("figcaption")
    if figcaption is not None:
        tag = figcaption.query_selector(".ltx_tag_figure")
        tag_text = _escape_inline_text(trim(tag.text_content)) if tag is not None else ""
        caption = trim(f"{tag_text} {_turndown(figcaption.inner_html)}")
    joined = "\n\n".join(part for part in parts if part)
    return f"{joined}\n\n{caption}\n\n"


def _image(content: str, node: Element) -> str:
    alt = _escape_inline_text(node.get_attribute("alt") or "")
    src = _format_link_destination(_best_image_src(node))
    return f"![{alt}]({src}{_format_link_title(node.get_attribute('title'))})" if src else ""


_EMBED_HOST = js_re(r"/(?:youtube\.com|youtube-nocookie\.com|youtu\.be)|(?:twitter\.com|x\.com)/")
_YOUTUBE = js_re(
    r"/(?:https?:\/\/)?(?:www\.)?(?:youtube\.com|youtube-nocookie\.com|youtu\.be)\/(?:embed\/|watch\?v=)?([a-zA-Z0-9_-]+)/"
)
_TWEET = js_re(r"/(?:https?:\/\/)?(?:www\.)?(?:twitter\.com|x\.com)\/([A-Za-z0-9_]+)\/status\/([0-9]+)/")
_TWEET_EMBED = js_re(r"/(?:https?:\/\/)?(?:platform\.)?twitter\.com\/embed\/Tweet\.html\?.*?id=([0-9]+)/")


def _is_embed(node: Element) -> bool:
    src = node.get_attribute("src")
    return bool(src) and _EMBED_HOST.test(src)


def _embed(content: str, node: Element) -> str:
    src = node.get_attribute("src") or ""
    if m := _YOUTUBE.match(src):
        return _format_embed(f"https://www.youtube.com/watch?v={m[1]}")
    if m := _TWEET.match(src):
        return _format_embed(f"https://x.com/{m[1]}/status/{m[2]}")
    if m := _TWEET_EMBED.match(src):
        return _format_embed(f"https://x.com/i/status/{m[1]}")
    return content


# Links

_HEADINGS = frozenset(["H1", "H2", "H3", "H4", "H5", "H6"])


def _link(content: str, node: Element) -> str:
    destination = _format_link_destination(node.get_attribute("href") or "")
    if not destination:
        return content
    return f"[{content}]({destination}{_format_link_title(node.get_attribute('title'))})"


def _is_link_around_heading(node: Element) -> bool:
    if node.node_name != "A" or node.first_child is node.last_child:
        return False
    return any(child.node_name in _HEADINGS for child in node.children)


def _link_around_heading(content: str, node: Element) -> str:
    heading = node.query_selector("h1, h2, h3, h4, h5, h6")
    assert heading is not None
    heading_markdown = _turndown(heading.outer_html)
    heading.remove()
    markdown = f"{heading_markdown}\n\n{_turndown(node.inner_html)}\n\n"
    destination = _format_link_destination(node.get_attribute("href") or "")
    if destination:
        markdown += f"[View original]({destination}{_format_link_title(node.get_attribute('title'))})"
    return markdown


# Footnotes

_REFERENCE_SUFFIX = js_re(r"/-\d+$/")
_CITE_NOTE = js_re(r"/cite_note-(.+)/")
_BACKLINK = js_re(r"/\s*↩︎$/")


def _is_citation(node: Element) -> bool:
    return node.node_name == "SUP" and (node.get_attribute("id") or "").startswith("fnref:")


def _citation(content: str, node: Element) -> str:
    reference_id = (node.get_attribute("id") or "").removeprefix("fnref:")
    # Nested conversions may not contain the footnote definition.
    link = node.query_selector('a[href^="#fn:"]')
    primary_id = _decode_fragment((link.get_attribute("href") or "").removeprefix("#fn:")) if link else ""
    if not primary_id:
        document = node.owner_document
        is_defined = document is not None and document.get_element_by_id(f"fn:{reference_id}") is not None
        primary_id = reference_id if is_defined else _REFERENCE_SUFFIX.replace(reference_id, "")
    return f"[^{_format_footnote_id(primary_id)}]"


def _is_footnotes_list(node: Element) -> bool:
    parent = node.parent_node
    return node.node_name == "OL" and isinstance(parent, Element) and parent.get_attribute("id") == "footnotes"


def _footnotes_list(content: str, node: Element) -> str:
    references = []
    for li in node.children:
        id_ = li.get_attribute("id")
        if id_ is not None:
            if id_.startswith("fn:"):
                id_ = id_.removeprefix("fn:")
            elif m := _CITE_NOTE.match(id_.split("/")[-1]):
                id_ = m[1]
        sup = li.query_selector("sup")
        if sup is not None and trim(sup.text_content) == id_:
            sup.remove()
        text = trim(_BACKLINK.replace(_turndown(li.inner_html), ""))
        references.append(f"[^{_format_footnote_id(id_ or '')}]: {text}")
    return "\n\n" + "\n\n".join(references) + "\n\n"


def _is_footnote_backlink(node: Element) -> bool:
    return "#fnref" in (node.get_attribute("href") or "") or _has_class(node, "footnote-backref")


# Code

_LANGUAGE_CLASS = js_re(r"/language-(\w+)/")


def _preformatted(content: str, node: Element) -> str:
    code = node.query_selector("code")
    if code is None:
        return content
    class_match = _LANGUAGE_CLASS.match(code.class_name)
    language = (
        code.get_attribute("data-lang")
        or code.get_attribute("data-language")
        or (class_match[1] if class_match else "")
        or node.get_attribute("data-language")
        or ""
    )
    return _format_fenced_code(code.text_content, language)


# Math

_TEX_ANNOTATION = 'annotation[encoding="application/x-tex"]'
_LATEX_SOURCE = js_re(r"/\\[a-zA-Z]+|[_^{}]|[$&]|\\\\|\\begin\{/")
_HYPHENATED_WORDS = js_re(r"/[a-zA-Z]{3,}-[a-zA-Z]{2,}/")
_LATEX_ENVIRONMENT = js_re(r"/\\begin\{[^}]+\}/")
_BARE_MATRIX = js_re(r"/^\\begin\{matrix\}([\s\S]*?)\\end\{matrix\}$/")


def _nested_equations(element: Element) -> str:
    equations = []
    for el in element.query_selector_all("math"):
        annotation = el.query_selector(_TEX_ANNOTATION)
        latex = trim(annotation.text_content) if annotation else ""
        latex = latex or trim(el.get_attribute("alttext") or "")
        is_inline = el.closest(".ltx_eqn_inline, .mwe-math-element-inline") is not None
        equations.append(_format_math(latex, not is_inline) if latex else "")
    return "\n\n".join(equations)


def _is_trustworthy_latex(value: str, has_complex_mathml: bool) -> bool:
    if _LATEX_SOURCE.test(value):
        return True
    if not trim(value) or has_complex_mathml:
        return False
    # Rendered prose such as "fan-outfan-in" can end up in data-latex. Keep symbolic text such
    # as "AB" or "A, B", and prefer the MathML for hyphenated word fragments.
    return not _HYPHENATED_WORDS.test(trim(value))


def _extract_latex(element: Element) -> str:
    annotation = element.query_selector(_TEX_ANNOTATION)
    if annotation is not None and trim(annotation.text_content):
        return trim(annotation.text_content)

    candidates = [v for v in (element.get_attribute("data-latex"), element.get_attribute("alttext")) if v]
    has_mathml = any(c.namespace_uri == MATHML_NS or c.node_name.lower() in _MATHML_NAMES for c in element.children)
    has_complex_mathml = any(
        el.node_name.lower() in _COMPLEX_MATHML_NAMES for el in [element, *element.query_selector_all("*")]
    )
    for value in candidates:
        if not has_mathml or _is_trustworthy_latex(value, has_complex_mathml):
            return trim(value)

    # Some renderers, such as MathJax SVG, embed no LaTeX.
    if element.node_name.lower() == "math" and has_mathml:
        mathml = element.outer_html.replace("&amp;nbsp;", "&#xA0;").replace("&nbsp;", "&#xA0;")
        try:
            converted = trim(mathml_to_latex(mathml))
        except Exception:
            converted = ""
        if converted:
            return converted
    return trim(candidates[0]) if candidates else ""


def _format_block_latex(latex: str) -> str:
    # The MathML converter wraps an unfenced <mtable> in a bare matrix. In block math it is an
    # aligned equation system, so align it at the & columns.
    bare_matrix = _BARE_MATRIX.match(latex)
    if bare_matrix and not _LATEX_ENVIRONMENT.test(bare_matrix[1]):
        return f"\\begin{{aligned}}\n{trim(bare_matrix[1])}\n\\end{{aligned}}"
    if _LATEX_ENVIRONMENT.test(latex):
        return latex
    if "\\\\" in latex or "&" in latex:
        return f"\\begin{{aligned}}\n{latex}\n\\end{{aligned}}"
    return latex


def _is_blank_text(node: Node | None) -> bool:
    return isinstance(node, Text) and not trim(node.data)


def _is_only_math_in_paragraph(element: Element) -> bool:
    parent = element.parent_node
    if parent is None or parent.node_name.lower() != "p":
        return False
    return all(child is element or _is_blank_text(child) for child in parent.child_nodes)


def _follows_paragraph(element: Element) -> bool:
    wrapper = element.parent_node
    if not isinstance(wrapper, Element) or not _has_class(wrapper, "mwe-math-element"):
        return False
    return wrapper.previous_sibling is not None and wrapper.previous_sibling.node_name.lower() == "p"


def _is_word_char(char: str) -> bool:
    # JavaScript sees half of a surrogate pair here, which is no letter.
    return bool(char) and ord(char) <= 0xFFFF and unicodedata.category(char)[0] in "LN"


def _is_math(node: Element) -> bool:
    return node.node_name.lower() == "math" or _has_class(
        node, "mwe-math-element", "mwe-math-fallback-image-inline", "mwe-math-fallback-image-display"
    )


def _math(content: str, node: Element) -> str:
    latex = _extract_latex(node)
    if node.closest("table") is None and (
        node.get_attribute("display") == "block"
        or _has_class(node, "mwe-math-fallback-image-display")
        or _is_only_math_in_paragraph(node)
        or _follows_paragraph(node)
    ):
        return _format_math(_format_block_latex(latex), True)

    # Inline math needs a space only next to a letter or a digit.
    before, after = node.previous_sibling, node.next_sibling
    text = node.text_content
    left = right = ""
    if before is not None and not _is_blank_text(before):
        if trim(text[:1]) == text[:1] and _is_word_char(before.text_content[-1:]):
            left = " "
    if after is not None and not _is_blank_text(after):
        if trim(text[-1:]) == text[-1:] and _is_word_char(after.text_content[:1]):
            right = " "
    return f"{left}{_format_math(latex, False)}{right}"


def _katex(content: str, node: Element) -> str:
    latex = node.get_attribute("data-latex")
    if not latex:
        annotation = node.query_selector(f".katex-mathml {_TEX_ANNOTATION}")
        latex = annotation.text_content if annotation else ""
    latex = latex or trim(node.text_content)
    math_element = node.query_selector(".katex-mathml math")
    is_inline = _has_class(node, "math-inline") or (
        math_element is not None and math_element.get_attribute("display") != "block"
    )
    return _format_math(latex, not is_inline)


# Callouts

_CALLOUT_TYPE = js_re(r"/^[a-z0-9_-]+$/i")


def _is_callout(node: Element) -> bool:
    return bool(node.get_attribute("data-callout")) and _has_class(node, "callout")


def _callout(content: str, node: Element) -> str:
    type_ = node.get_attribute("data-callout") or "note"
    if not _CALLOUT_TYPE.test(type_):
        type_ = "note"
    fold = node.get_attribute("data-callout-fold")
    fold_indicator = fold if fold in ("-", "+") else ""

    title_inner = node.query_selector(".callout-title-inner")
    title = trim(title_inner.text_content) if title_inner else ""
    title = _escape_inline_text(title or type_[0].upper() + type_[1:])
    title_element = node.query_selector(".callout-title")
    if title_element is not None:
        title_element.remove()

    body = trim(_turndown((node.query_selector(".callout-content") or node).inner_html))
    quoted = "\n".join(f"> {line}" for line in body.split("\n"))
    return f"\n\n> [!{type_}]{fold_indicator} {title}\n{quoted}\n\n"


def _create_service() -> TurndownService:
    # Later rules win, so the order is part of the behavior.
    service = TurndownService(keep_replacement=_keep_as_html, escape=_escape_text)
    service.add_rule("table", _table)
    service.remove("style", "script")
    service.keep("iframe", "video", "audio", "sup", "sub", "svg", "math")
    service.add_rule("button", lambda content, node: content)
    service.add_rule(("ul", "ol"), _list)
    service.add_rule("li", _list_item)
    service.add_rule("figure", _figure)
    service.add_rule("img", _image)
    service.add_rule(_is_embed, _embed)
    service.add_rule("mark", lambda content, node: f"=={content}==")
    service.add_rule(lambda node: node.node_name in ("DEL", "S", "STRIKE"), lambda content, node: f"~~{content}~~")
    service.add_rule("a", _link)
    service.add_rule(_is_link_around_heading, _link_around_heading)
    service.add_rule(lambda node: node.node_name == "OL" and _has_class(node, "ltx_enumerate"), _arxiv_enumerate)
    service.add_rule(_is_citation, _citation)
    service.add_rule(_is_footnotes_list, _footnotes_list)
    service.add_rule(_is_footnote_backlink, lambda content, node: "")
    service.add_rule(lambda node: node.node_name == "PRE", _preformatted)
    service.add_rule(_is_math, _math)
    service.add_rule(lambda node: _has_class(node, "math", "katex"), _katex)
    service.add_rule(_is_callout, _callout)
    return service


_SERVICE = _create_service()

_WBR = js_re(r"/<wbr\s*\/?>/gi")
_LEADING_TITLE = js_re(r"/^# .+\n+/")
# Empty links such as [](example.com), and the lines they leave empty. Not image links.
_EMPTY_LINK_LINE = js_re(r"/^[ \t]*(?<!!)\[]\([^)]+\)[ \t]*\n/gm")
_EMPTY_LINK = js_re(r"/(?<!!)\[]\([^)]+\)/g")
# "Yey!![IMG](url)" becomes "Yey! ![IMG](url)", so the "!" isn't read as part of the image.
_BANG_BEFORE_IMAGE = js_re(r"/!(?=!\[|\[!\[)/g")
_EXTRA_NEWLINES = js_re(r"/\n{3,}/g")


def _tidy(text: str) -> str:
    text = _EMPTY_LINK_LINE.replace(text, "")
    text = _EMPTY_LINK.replace(text, "")
    text = _BANG_BEFORE_IMAGE.replace(text, "! ")
    text = _EXTRA_NEWLINES.replace(text, "\n\n")
    return _BLANK_QUOTE_LINE_RUN.replace(text, "$1")


def html_to_markdown(html: str) -> str:
    """Convert HTML to Markdown. Equal to upstream ``createMarkdownContent(html, url)``."""
    # Word break hints are invisible in browsers but would insert spaces here.
    markdown = _turndown(_WBR.replace(html, ""))
    # The page title is metadata, so drop it from the start of the content.
    markdown = _LEADING_TITLE.replace(markdown, "")
    return trim(transform_outside_code_fences(markdown, _tidy))
