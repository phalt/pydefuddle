"""Port of upstream ``src/standardize.ts``."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from typing import Protocol

from pydefuddle._js import WHITESPACE, js_re, trim
from pydefuddle.constants import (
    ALLOWED_ATTRIBUTES,
    ALLOWED_ATTRIBUTES_DEBUG,
    ALLOWED_EMPTY_ELEMENTS,
    BLOCK_ELEMENTS_SELECTOR,
    BLOCK_ELEMENTS_SET,
    BLOCK_LEVEL_ELEMENTS,
    INLINE_ELEMENTS,
    PRESERVE_ELEMENTS,
    TAILWIND_COLORS,
    TAILWIND_SPECIAL,
    TW_ARBITRARY_RE,
    TW_COLOR_CLASS_RE,
    TW_SPECIAL_CLASS_RE,
)
from pydefuddle.dom import SVG_NS, Comment, Document, Element, Node, Text
from pydefuddle.elements._rule import ElementRule
from pydefuddle.elements.code import code_block_rules
from pydefuddle.elements.headings import heading_rules, is_permalink_anchor, remove_permalink_anchors
from pydefuddle.elements.images import image_rules
from pydefuddle.elements.math import create_clean_math_el, math_rules
from pydefuddle.elements.math_base import (
    LOOKS_LIKE_LATEX_RE,
    extract_latex_from_image_src,
    wrap_raw_latex_delimiters,
)
from pydefuddle.utils import is_svg_element, normalize_text
from pydefuddle.utils.dom import is_direct_table_child, transfer_content

_HEADINGS = "h1, h2, h3, h4, h5, h6"
_SPACES = js_re(r"/\s+/")


class PageMetadata(Protocol):
    title: str
    language: str


def standardize_extractor_output(element: Element, debug: bool = False) -> None:
    """The steps that apply to HTML that does not come from the page's main content, such as schema.org text."""
    _strip_unwanted_attributes(element, debug, extractor_output=True)
    if not debug:
        _remove_empty_elements(element)
    _strip_extra_br_elements(element)


def standardize_content(element: Element, metadata: PageMetadata, doc: Document, debug: bool = False) -> None:
    _standardize_drop_caps(element)
    _standardize_spaces(element)
    _remove_html_comments(element)
    _standardize_headings(element, metadata.title, doc)
    _wrap_preformatted_code(element, doc)
    _standardize_elements(element, doc)
    _resolve_svg_colors(element)

    # Debug mode keeps the page's structure, so that it can be inspected.
    if debug:
        _strip_unwanted_attributes(element, debug)
        _remove_trailing_headings(element)
        _strip_extra_br_elements(element)
        return

    _replace_custom_elements(element, doc)
    _convert_data_as_spans(element, doc)
    _convert_block_spans(element, doc)
    _unwrap_layout_tables(element)
    _flatten_wrapper_elements(element, doc)
    remove_permalink_anchors(element)
    _strip_unwanted_attributes(element, debug)
    _unwrap_bare_spans(element)
    _unwrap_special_links(element, doc)
    for obsolete in element.query_selector_all("object, embed, applet"):
        obsolete.remove()
    _remove_empty_elements(element)
    _remove_trailing_headings(element)
    remove_orphaned_dividers(element)
    _flatten_wrapper_elements(element, doc)
    remove_orphaned_dividers(element)
    _strip_extra_br_elements(element)
    _remove_empty_lines(element, doc, _keeps_space_before_high_punctuation(metadata.language))


# Helpers


def _tag(node: Node | None) -> str:
    """The lower case tag name, or ``""`` for other nodes."""
    return node.local_name.lower() if isinstance(node, Element) else ""


def _has_text(el: Element) -> bool:
    """``!!el.textContent.trim()``, without joining the text."""
    return any(isinstance(node, Text) and trim(node.data) for node in el.descendants())


def _is_blank_text(node: Node | None) -> bool:
    return isinstance(node, Text) and not trim(node.data)


def _unwrap(el: Element) -> None:
    el.before(*el.child_nodes)
    el.remove()


def _convert(el: Element, tag: str, doc: Document) -> Element:
    """Move the children of ``el`` to a new ``tag`` element that takes its place."""
    replacement = doc.create_element(tag)
    transfer_content(el, replacement)
    el.replace_with(replacement)
    return replacement


def _copy_allowed_attributes(source: Element, target: Element) -> None:
    for name, value in source.attributes.items():
        if name in ALLOWED_ATTRIBUTES:
            target.set_attribute(name, value)


# Role rules


def _transform_paragraph(el: Element, doc: Document) -> Element:
    p = doc.create_element("p")
    transfer_content(el, p)
    _copy_allowed_attributes(el, p)
    return p


_ORDERED_LABEL = js_re(r"/^\d+\)/")


def _create_list(el: Element, doc: Document) -> Element:
    label = el.query_selector('div[role="listitem"] .label')
    is_ordered = label is not None and _ORDERED_LABEL.test(trim(label.text_content))
    return doc.create_element("ol" if is_ordered else "ul")


def _convert_role_paragraphs(content: Element, doc: Document) -> None:
    for div in content.query_selector_all('div[role="paragraph"]'):
        _convert(div, "p", doc)


def _transform_list(el: Element, doc: Document, nested: bool = False) -> Element:
    list_ = _create_list(el, doc)
    for item in el.query_selector_all('div[role="listitem"]'):
        li = doc.create_element("li")
        content = item.query_selector(".content")
        if content:
            _convert_role_paragraphs(content, doc)
            if not nested:
                for nested_list in content.query_selector_all('div[role="list"]'):
                    nested_list.replace_with(_transform_list(nested_list, doc, nested=True))
            transfer_content(content, li)
        list_.append_child(li)
    return list_


def _transform_list_item(el: Element, doc: Document) -> Element:
    content = el.query_selector(".content")
    if not content:
        return el
    _convert_role_paragraphs(content, doc)
    return content


_ELEMENT_STANDARDIZATION_RULES: list[ElementRule] = [
    *math_rules,
    *code_block_rules,
    *heading_rules,
    *image_rules,
    ElementRule('div[data-testid^="paragraph"], div[role="paragraph"]', "p", _transform_paragraph),
    ElementRule('div[role="list"]', "ul", _transform_list),
    ElementRule('div[role="listitem"]', "li", _transform_list_item),
]


_PRE_WHITE_SPACE = js_re(r"/white-space\s*:\s*pre/")


def _wrap_preformatted_code(element: Element, doc: Document) -> None:
    for code in element.query_selector_all("code"):
        if code.closest("pre"):
            continue
        if not _PRE_WHITE_SPACE.test(code.get_attribute("style") or "") and not _is_line_broken_code_block(code):
            continue
        pre = doc.create_element("pre")
        code.before(pre)
        pre.append_child(code)


def _is_line_broken_code_block(code: Element) -> bool:
    """True if ``<br>`` marks code lines: the code stands alone in its block, not in prose or a table cell."""
    if not code.query_selector("br") or code.closest("td, th"):
        return False
    parent = code.parent_element
    return parent is not None and trim(parent.text_content) == trim(code.text_content)


def _prose_text_nodes(element: Element, skip_svg: bool = False) -> list[Text]:
    """Text nodes outside ``<pre>`` and ``<code>``."""

    def is_skipped(el: Element) -> bool:
        return _tag(el) in ("pre", "code") or (skip_svg and (el.namespace_uri == SVG_NS or _tag(el) == "svg"))

    if skip_svg and is_svg_element(element):
        return []
    out: list[Text] = []
    stack: list[Node] = [element]
    while stack:
        node = stack.pop()
        if isinstance(node, Text):
            out.append(node)
        elif not isinstance(node, Element) or not is_skipped(node):
            stack.extend(reversed(node.child_nodes))
    return out


def _standardize_spaces(element: Element) -> None:
    for node in _prose_text_nodes(element, skip_svg=True):
        node.data = node.data.replace("\u00a0", " ")


def _has_content_after(el: Element, root: Element) -> bool:
    current: Element | None = el
    while current is not None and current is not root:
        sibling = current.next_sibling
        while sibling is not None:
            if isinstance(sibling, Text):
                if trim(sibling.data):
                    return True
            elif isinstance(sibling, Element) and _has_text(sibling):
                return True
            sibling = sibling.next_sibling
        current = current.parent_element
    return False


def _remove_trailing_headings(element: Element) -> None:
    for heading in reversed(element.query_selector_all(_HEADINGS)):
        if _has_content_after(heading, element):
            break
        heading.remove()


def remove_orphaned_dividers(element: Element) -> None:
    """Remove leading and trailing ``<hr>`` elements, and repeated ones."""
    while _tag(hr := _skip_blank(element.first_child)) == "hr":
        hr.remove()
    while _tag(hr := _skip_blank(element.last_child, forward=False)) == "hr":
        hr.remove()

    for hr in element.query_selector_all("hr"):
        if hr.parent_node is None:
            continue
        while _tag(repeated := _skip_blank(hr.next_sibling)) == "hr":
            repeated.remove()


def _standardize_headings(element: Element, title: str, doc: Document) -> None:
    for h1 in element.get_elements_by_tag_name("h1"):
        _copy_allowed_attributes(h1, _convert(h1, "h2", doc))

    first = next(iter(element.get_elements_by_tag_name("h2")), None)
    if first is None:
        return
    # Permalink anchors are only removed later.
    permalink_text = "".join(a.text_content for a in first.query_selector_all("a") if is_permalink_anchor(a))
    normalized_title = normalize_text(title)
    if normalized_title and normalized_title == normalize_text(first.text_content.replace(permalink_text, "", 1)):
        first.remove()


def _remove_html_comments(element: Element) -> None:
    for comment in [node for node in element.descendants() if isinstance(node, Comment)]:
        comment.remove()


_CALLOUT_CLASS = js_re(r"/^callout(?:-|$)/")


def _is_meaningful_attribute(tag: str, name: str, value: str) -> bool:
    if name == "id":
        return value.startswith(("fnref:", "fn:")) or value == "footnotes"
    if name == "class":
        return (
            (tag == "code" and value.startswith("language-"))
            or value == "footnote-backref"
            or _CALLOUT_CLASS.test(value)
        )
    return False


# The classes that upstream's extractors write themselves.
_EXTRACTOR_CLASS = js_re(
    r"/^(?:bluesky|discourse|github|gmail|hackernews|linkedin|lwn|mastodon|reddit|threads|twitter|bilibili|youtube"
    r"|(?:comments?|posts?|quoted-post|x-article)(?:-[\w-]+)?|transcript|transcript-segment|timestamp|speaker-\d+)$/"
)


def _is_extractor_attribute(el: Element, name: str) -> bool:
    return name == "data-defuddle" or (name == "data-timestamp" and "timestamp" in el.class_list)


def _strip_unwanted_attributes(element: Element, debug: bool, extractor_output: bool = False) -> None:
    for el in [element, *element.query_selector_all("*")]:
        # SVG needs its attributes to render. Its classes are dead without the page's CSS.
        if is_svg_element(el):
            if not debug:
                el.remove_attribute("class")
            continue
        tag = _tag(el)
        for name, value in list(el.attributes.items()):
            lower = name.lower()
            if lower in ALLOWED_ATTRIBUTES or _is_meaningful_attribute(tag, lower, value):
                continue
            if extractor_output:
                if _is_extractor_attribute(el, lower):
                    continue
                if lower == "class" and not debug:
                    kept = " ".join(token for token in _SPACES.split(value) if _EXTRACTOR_CLASS.test(token))
                    if kept:
                        el.attributes[name] = kept
                        continue
            if debug and (lower in ALLOWED_ATTRIBUTES_DEBUG or lower.startswith("data-")):
                continue
            del el.attributes[name]


def _unwrap_layout_tables(element: Element) -> None:
    """Replace a table with its content if only one cell has text and that cell holds one block."""
    for table in element.query_selector_all("table"):
        if table.parent_node is None or table.query_selector("thead, tfoot, th, caption"):
            continue
        cells = table.query_selector_all(":scope > tbody > tr > td, :scope > tr > td")
        cells = [cell for cell in cells if _has_text(cell)]
        if len(cells) != 1:
            continue
        children = [child for child in cells[0].children if _has_text(child)]
        if len(children) == 1 and _tag(children[0]) in BLOCK_LEVEL_ELEMENTS:
            table.replace_with(children[0])


def _replace_custom_elements(element: Element, doc: Document) -> None:
    """Turn custom elements into divs, so they are flattened as blocks and not kept as inline."""
    custom = [
        el
        for el in element.query_selector_all("*")
        if "-" in el.tag_name and _tag(el) not in INLINE_ELEMENTS and not is_svg_element(el)
    ]
    for el in reversed(custom):
        if el.parent_node is not None:
            _convert(el, "div", doc)


def _standardize_drop_caps(element: Element) -> None:
    """Merge ``<span data-caps="initial">T</span><small>HE</small>``, which would read "T HE"."""
    caps = element.query_selector_all('span[data-caps="initial"]')
    for span in caps:
        if span.parent_node is None:
            continue
        following = span.next_element_sibling
        if following is not None and following.tag_name == "SMALL":
            span.before(span.text_content + following.text_content)
            following.remove()
            span.remove()
        else:
            _unwrap(span)
    if caps:
        element.normalize()


_DATA_AS_ALLOWED = frozenset(["p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote"])


def _convert_data_as_spans(element: Element, doc: Document) -> None:
    """Convert ``<span data-as="p">``, which Mintlify uses for paragraphs that hold blocks."""
    for span in element.query_selector_all("span[data-as]"):
        target = (span.get_attribute("data-as") or "").lower()
        if span.parent_node is not None and target in _DATA_AS_ALLOWED:
            _convert(span, target, doc)


_TW_BLOCK = js_re(r"/(?:^|\s)block(?:\s|$)/")
_DISPLAY_BLOCK = js_re(r"/display\s*:\s*block/i")


def _convert_block_spans(element: Element, doc: Document) -> None:
    """Convert spans styled as blocks, for example Grokipedia's paragraphs, before their styles are stripped."""
    for span in element.query_selector_all('span[class*="block"], span[style*="block"]'):
        if span.parent_node is None:
            continue
        is_block = _TW_BLOCK.test(span.class_name) or _DISPLAY_BLOCK.test(span.get_attribute("style") or "")
        if is_block and _has_text(span):
            _convert(span, "p", doc)


def _unwrap_bare_spans(element: Element) -> None:
    unwrapped = False
    for span in reversed(element.query_selector_all("span")):
        if span.parent_node is not None and not span.attributes:
            _unwrap(span)
            unwrapped = True
    if unwrapped:
        element.normalize()


def _unwrap_special_links(element: Element, doc: Document) -> None:
    # Markdown can't have links in inline code.
    for link in element.query_selector_all("code a"):
        _unwrap(link)
    for link in element.query_selector_all('a[href^="javascript:"]'):
        _unwrap(link)

    # A link around a whole card: move it into the card's heading.
    for link in element.query_selector_all("a"):
        href = link.get_attribute("href")
        if not href or href.startswith("#"):
            continue
        heading = next((c for c in link.children if c.tag_name in ("H1", "H2", "H3", "H4", "H5", "H6")), None)
        if heading is None:
            continue
        inner = doc.create_element("a")
        inner.set_attribute("href", href)
        transfer_content(heading, inner)
        heading.append_child(inner)
        _unwrap(link)

    for link in element.query_selector_all('a[href^="#"]'):
        if link.query_selector(_HEADINGS):
            _unwrap(link)


# SVG colors


_LIGHT_DARK = js_re(r"/light-dark\(\s*([^,]+?)\s*,\s*[^)]+?\)/g")
_CSS_VAR = js_re(r"/var\(--([^,)]+)(?:,\s*([^)]+))?\)/")
_CSS_VARS = js_re(r"/var\(--[^,)]+(?:,\s*[^)]+)?\)/g")
_TW_VAR_NAME = js_re(r"/(?:^|-)([a-z]+)-(\d{2,3})$/")
_SVG_COLOR_ATTRS = ("fill", "stroke", "color", "stop-color", "flood-color", "lighting-color")
_SEMANTIC_COLORS = [
    (("background", "card", "surface", "bg"), "Canvas"),
    (("border", "divider", "separator"), "#ccc"),
    (("muted", "subtle", "secondary", "placeholder"), "#888"),
]


def _use_light_color(value: str) -> str:
    return _LIGHT_DARK.replace(value, lambda m: trim(m[1]))


def _resolve_css_color(value: str) -> str:
    """Replace ``var()`` with its fallback, or with a color guessed from the variable's name."""
    value = _use_light_color(value)
    if "var(" not in value:
        return value
    m = _CSS_VAR.match(value)
    if m:
        fallback = trim(m[2] or "")
        if fallback and "var(" not in fallback:
            return fallback
        name = m[1].lower()
        tailwind = _TW_VAR_NAME.match(name)
        if tailwind:
            color = TAILWIND_COLORS.get(tailwind[1], {}).get(tailwind[2])
            if color:
                return color
        if name.endswith("-black"):
            return "#000"
        if name.endswith("-white"):
            return "#fff"
        for words, color in _SEMANTIC_COLORS:
            if any(word in name for word in words):
                return color
    return "currentColor"


def _resolve_svg_colors(element: Element) -> None:
    """Replace colors that need the page's CSS, so that SVGs stay legible without it."""
    for svg in element.query_selector_all("svg"):
        for el in [svg, *svg.query_selector_all("*")]:
            for name in _SVG_COLOR_ATTRS:
                value = el.get_attribute(name)
                if value and ("var(" in value or "light-dark(" in value):
                    el.set_attribute(name, _resolve_css_color(value))
            style = el.get_attribute("style")
            if style and ("var(" in style or "light-dark(" in style):
                resolved = _CSS_VARS.replace(_use_light_color(style), lambda m: _resolve_css_color(m[0]))
                el.set_attribute("style", resolved)
            _resolve_tailwind_classes(el)
        _apply_svg_fallback_styles(svg)


_SVG_FILLED_TAGS = frozenset(["path", "rect", "circle", "ellipse", "polygon"])
_SVG_STROKE_TAGS = frozenset(["line", "polyline"])
_SVG_TEXT_TAGS = frozenset(["text", "tspan"])
_SVG_STYLED_TAGS = _SVG_FILLED_TAGS | _SVG_STROKE_TAGS | _SVG_TEXT_TAGS
_SVG_NON_RENDERED_ANCESTOR = "defs, clipPath, mask, pattern, marker"
_GRIDLINE_STROKE_OPACITY = "0.2"
_CLOSED_PATH = js_re(r"/Z\s*$/i")
# These match "fill:", but not "fill-opacity:".
_STYLE_PROPS = {"fill": js_re(r"/(?:^|;)\s*fill\s*:/"), "stroke": js_re(r"/(?:^|;)\s*stroke\s*:/")}


def _sets_svg_prop(el: Element, prop: str) -> bool:
    return el.has_attribute(prop) or _STYLE_PROPS[prop].test(el.get_attribute("style") or "")


def _apply_svg_fallback_styles(svg: Element) -> None:
    """Give classed shapes a fill or stroke if the SVG's styles were in the page's CSS."""
    if svg.query_selector("style"):
        return
    styled = [
        el
        for el in svg.query_selector_all("*")
        if _tag(el) in _SVG_STYLED_TAGS and el.get_attribute("class") and not el.closest(_SVG_NON_RENDERED_ANCESTOR)
    ]
    if all(_tag(el) not in _SVG_FILLED_TAGS or _sets_svg_prop(el, "fill") for el in styled):
        return

    for el in styled:
        tag = _tag(el)
        if tag in _SVG_TEXT_TAGS:
            if not _sets_svg_prop(el, "fill"):
                el.set_attribute("fill", "currentColor")
            continue

        has_fill = el.has_attribute("fill") and el.get_attribute("fill") != "none"
        is_filled = tag in _SVG_FILLED_TAGS
        if is_filled and not _sets_svg_prop(el, "fill"):
            el.set_attribute("fill", "none")
        if _sets_svg_prop(el, "stroke"):
            continue
        if not is_filled:
            el.set_attribute("stroke", "currentColor")
            if not el.has_attribute("stroke-opacity"):
                el.set_attribute("stroke-opacity", _GRIDLINE_STROKE_OPACITY)
        elif not has_fill and not _CLOSED_PATH.test(trim(el.get_attribute("d") or "")):
            el.set_attribute("stroke", "currentColor")


_FONT_CLASSES = {
    "font-semibold": "font-weight:600",
    "font-bold": "font-weight:700",
    "font-medium": "font-weight:500",
    "font-mono": "font-family:monospace",
}


def _with_opacity(color: str, percent: int) -> str:
    red, green, blue = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    alpha = percent // 100 if percent % 100 == 0 else percent / 100
    return f"rgba({red},{green},{blue},{alpha})"


def _resolve_tailwind_classes(el: Element) -> None:
    class_name = el.get_attribute("class")
    if not class_name:
        return
    tokens = _SPACES.split(class_name)
    keep: list[str] = []
    styles: list[str] = []
    for token in tokens:
        m = TW_COLOR_CLASS_RE.match(token)
        color = TAILWIND_COLORS.get(m[2], {}).get(m[3]) if m else None
        if m and color:
            el.set_attribute(m[1], _with_opacity(color, int(m[4])) if m[4] else color)
            continue
        m = TW_SPECIAL_CLASS_RE.match(token)
        if m:
            el.set_attribute(m[1], TAILWIND_SPECIAL[m[2]])
            continue
        m = TW_ARBITRARY_RE.match(token)
        if m and not m[1].startswith(("#", "rgb", "hsl")):
            styles.append(f"font-size:{m[1]}")
        elif token in _FONT_CLASSES:
            styles.append(_FONT_CLASSES[token])
        else:
            keep.append(token)

    if len(keep) == len(tokens):
        return
    if keep:
        el.set_attribute("class", " ".join(keep))
    else:
        el.remove_attribute("class")
    if styles:
        existing = el.get_attribute("style") or ""
        separator = ";" if existing and not existing.endswith(";") else ""
        el.set_attribute("style", existing + separator + ";".join(styles))


# Empty elements and line breaks


def _is_empty_element(el: Element) -> bool:
    tag = _tag(el)
    if tag in ALLOWED_EMPTY_ELEMENTS:
        return False
    # Empty MathML nodes can be argument slots, spacing or matrix cells.
    if el.parent_element is not None and el.parent_element.closest("math"):
        return False
    if tag == "math" and trim(el.get_attribute("data-latex") or ""):
        return False

    # What is left of a list of links or tags.
    if el.tag_name == "DIV":
        children = el.children
        if children and all(c.tag_name == "SPAN" and trim(c.text_content) in (",", "") for c in children):
            return True

    def is_spacer(node: Node) -> bool:
        return _tag(node) == "br" or (isinstance(node, Text) and not trim(node.data) and "\u00a0" not in node.data)

    return all(is_spacer(node) for node in el.child_nodes)


def _remove_empty_elements(element: Element) -> None:
    for el in reversed(element.query_selector_all("*")):
        if el.parent_node is not None and _is_empty_element(el):
            el.remove()


def _strip_extra_br_elements(element: Element) -> None:
    run: list[Element] = []
    for br in element.get_elements_by_tag_name("br"):
        if run and _skip_blank(br.previous_sibling, forward=False) is run[-1]:
            run.append(br)
            continue
        for extra in run[2:]:
            extra.remove()
        run = [br]
    for extra in run[2:]:
        extra.remove()

    # Block elements already produce spacing, so breaks next to them are redundant.
    for br in element.get_elements_by_tag_name("br"):
        parent = br.parent_element
        if parent is None or br.closest("pre, code"):
            continue
        parent_tag = _tag(parent)

        if parent_tag in BLOCK_LEVEL_ELEMENTS or parent_tag == "body":
            group = [br]
            following = _skip_blank(br.next_sibling)
            while isinstance(following, Element) and _tag(following) == "br":
                group.append(following)
                following = _skip_blank(following.next_sibling)
            previous = _skip_blank(br.previous_sibling, forward=False)
            after_block = _tag(previous) in BLOCK_LEVEL_ELEMENTS
            before_block = _tag(following) in BLOCK_LEVEL_ELEMENTS
            if previous is None or (after_block and (before_block or following is None)):
                for extra in group:
                    extra.remove()
                continue

        if parent_tag in BLOCK_LEVEL_ELEMENTS and _skip_blank(br.next_sibling) is None:
            br.remove()


def _skip_blank(node: Node | None, forward: bool = True) -> Node | None:
    """The first node from ``node`` on that is not whitespace-only text."""
    while _is_blank_text(node):
        assert node is not None
        node = node.next_sibling if forward else node.previous_sibling
    return node


# Whitespace


def _move_whitespace_outside(el: Element, doc: Document) -> None:
    """Move spaces at the ends of an inline element into its parent."""
    parent = el.parent_node
    if parent is None:
        return
    first = el.first_child
    if isinstance(first, Text) and (trimmed := first.data.lstrip(WHITESPACE)) != first.data:
        first.data = trimmed
        previous = el.previous_sibling
        if not (isinstance(previous, Text) and previous.data.endswith(" ")):
            parent.insert_before(doc.create_text_node(" "), el)
    last = el.last_child
    if isinstance(last, Text) and (trimmed := last.data.rstrip(WHITESPACE)) != last.data:
        last.data = trimmed
        following = el.next_sibling
        if not (isinstance(following, Text) and following.data.startswith(" ")):
            parent.insert_before(doc.create_text_node(" "), following)


def _is_footnote_ref(node: Node) -> bool:
    return isinstance(node, Element) and _tag(node) == "sup" and node.id.startswith("fnref:")


def _is_tight_inline(node: Node) -> bool:
    """True for elements that touch their neighbors, as in H<sub>2</sub>O."""
    return _tag(node) in ("sub", "sup", "code") and not _is_footnote_ref(node)


_FRENCH = js_re(r"/^fr(?:-|_|$)/i")


def _keeps_space_before_high_punctuation(language: str | None) -> bool:
    """French puts a space before ``? ! : ;``."""
    return _FRENCH.test(trim(language or ""))


_INVISIBLE = "\u200b\u200c\u200d\u200e\u200f\ufeff"
_LINE_ENDS = js_re(r"/[\n\r]+/g")
_TABS = js_re(r"/\t+/g")
_MULTIPLE_SPACES = js_re(r"/ {2,}/g")
# Not U+200C, which Persian uses.
_ZERO_WIDTH = js_re(r"/[\u200B\u200D\u200E\u200F\uFEFF]+/g")
_MULTIPLE_NBSP = js_re(r"/(?:\xA0){2,}/g")
_SPACE_BEFORE_PUNCTUATION = js_re(r"/\s+([,.!?:;])/g")
_SPACE_BEFORE_LOW_PUNCTUATION = js_re(r"/\s+([,.])/g")
_NO_SPACE_BEFORE = tuple(",.!?:;)]”’'—–")
_NO_SPACE_AFTER = tuple(",.!?:;([“‘'—–")


def _remove_empty_lines(element: Element, doc: Document, keep_space_before_high_punctuation: bool = False) -> None:
    before_punctuation = (
        _SPACE_BEFORE_LOW_PUNCTUATION if keep_space_before_high_punctuation else _SPACE_BEFORE_PUNCTUATION
    )
    for node in _prose_text_nodes(element):
        text = node.data
        if not text.strip(_INVISIBLE):
            node.remove()
            continue
        text = _LINE_ENDS.replace(text, " ")
        text = _TABS.replace(text, " ")
        text = _MULTIPLE_SPACES.replace(text, " ")
        text = before_punctuation.replace(text, "$1")
        text = _ZERO_WIDTH.replace(text, "")
        node.data = _MULTIPLE_NBSP.replace(text, "\u00a0")

    for el in _prose_elements_children_first(element):
        el.normalize()
        for end in ("first_child", "last_child"):
            while isinstance(child := getattr(el, end), Text) and not child.data.strip("\n\r\t" + _INVISIBLE):
                child.remove()
        if _tag(el) in INLINE_ELEMENTS:
            _move_whitespace_outside(el, doc)
        _separate_inline_children(el, doc)


def _prose_elements_children_first(element: Element) -> Iterator[Element]:
    """Elements outside ``<pre>`` and ``<code>``, each one after its children."""
    out: list[Element] = []
    stack = [element]
    while stack:
        el = stack.pop()
        if _tag(el) not in ("pre", "code"):
            out.append(el)
            stack.extend(el.children)
    return reversed(out)


def _separate_inline_children(el: Element, doc: Document) -> None:
    """Add a space between children where the page used CSS to separate them."""
    children = el.child_nodes
    for current, following in zip(children, children[1:], strict=False):
        if not isinstance(current, Element) and not isinstance(following, Element):
            continue
        if _is_tight_inline(current) or _is_tight_inline(following) or _is_footnote_ref(following):
            continue
        if isinstance(current, Text) and current.data.endswith(" "):
            continue
        if isinstance(following, Text) and following.data.startswith(" "):
            continue
        if following.text_content.startswith(_NO_SPACE_BEFORE):
            continue
        if current.text_content.rstrip(WHITESPACE).endswith(_NO_SPACE_AFTER):
            continue
        el.insert_before(doc.create_text_node(" "), following)


# Element rules, LaTeXML, tables and embeds


_LATEX_ENVIRONMENT = js_re(r"/\\begin\{/")


def _convert_latex_images(element: Element, doc: Document) -> None:
    for img in element.query_selector_all("img[src]"):
        src = img.get_attribute("src")
        if not src:
            continue
        latex = extract_latex_from_image_src(src)
        if not latex:
            alt = img.get_attribute("alt") or ""
            if not LOOKS_LIKE_LATEX_RE.test(alt):
                continue
            latex = alt
        parent = img.parent_element
        stands_alone = parent is not None and _tag(parent) == "p" and len(parent.child_nodes) == 1
        is_block = _LATEX_ENVIRONMENT.test(latex) or stands_alone
        img.replace_with(create_clean_math_el(None, latex, is_block, doc))


def _is_presentational(node: Node) -> bool:
    if isinstance(node, Text):
        return bool(trim(node.data))
    tag = _tag(node)
    if tag == "semantics":
        return any(_is_presentational(child) for child in node.child_nodes)
    return tag not in ("", "annotation", "annotation-xml")


def _convert_equation_tables(element: Element, doc: Document) -> None:
    """Replace LaTeXML's equation tables, as on arXiv, with their formulas."""
    for table in element.query_selector_all("table.ltx_equation, table.ltx_eqn_table, table.ltx_equationgroup"):
        is_block_table = "ltx_equation" in table.class_list or "ltx_equationgroup" in table.class_list
        formulas = []
        for math in table.query_selector_all("math"):
            annotation = math.query_selector('annotation[encoding="application/x-tex"]')
            latex = math.get_attribute("alttext") or (trim(annotation.text_content) if annotation else "")
            if not latex:
                continue
            clean = math.clone_node(True)
            assert isinstance(clean, Element)
            clean.set_attribute("xmlns", "http://www.w3.org/1998/Math/MathML")
            is_block = math.get_attribute("display") == "block" or is_block_table
            clean.set_attribute("display", "block" if is_block else "inline")
            clean.set_attribute("data-latex", latex)
            if not any(_is_presentational(child) for child in clean.child_nodes):
                clean.text_content = latex
            formulas.append(clean)
        if formulas:
            table.replace_with(*formulas)


def _remove_empty_tables(element: Element) -> None:
    for table in element.query_selector_all("table"):
        if table.parent_node is None:
            continue
        cells = table.query_selector_all("td, th")
        if (
            cells
            and not any(_has_text(cell) for cell in cells)
            and not table.query_selector("img, picture, video, audio, iframe, svg, math")
        ):
            table.remove()


def _unwrap_single_column_tables(element: Element) -> None:
    for table in element.query_selector_all("table"):
        if table.parent_node is None:
            continue
        cells = [cell for cell in table.query_selector_all("td, th") if is_direct_table_child(cell, table)]
        if any(cell.tag_name == "TH" for cell in cells):
            continue
        rows = [row for row in table.query_selector_all("tr") if is_direct_table_child(row, table)]
        cells_per_row = Counter(cell.parent_node for cell in cells)
        if not rows or any(cells_per_row[row] > 1 for row in rows):
            continue
        table.replace_with(*[node for cell in cells for node in cell.child_nodes])


def _convert_lite_youtube(element: Element, doc: Document) -> None:
    for el in element.query_selector_all("lite-youtube"):
        video_id = el.get_attribute("videoid")
        if not video_id:
            continue
        iframe = doc.create_element("iframe")
        # Upstream also sets iframe.allow, which only browsers turn into an attribute.
        iframe.attributes.update(
            {
                "width": "560",
                "height": "315",
                "src": f"https://www.youtube.com/embed/{video_id}",
                "title": el.get_attribute("videotitle") or "YouTube video player",
                "frameborder": "0",
                "allowfullscreen": "",
            }
        )
        el.replace_with(iframe)


def _standardize_elements(element: Element, doc: Document) -> None:
    wrap_raw_latex_delimiters(element, doc)
    _convert_latex_images(element, doc)

    for rule in _ELEMENT_STANDARDIZATION_RULES:
        if rule.fast_check and element.query_selector(rule.fast_check) is None:
            continue
        for el in element.query_selector_all(rule.selector):
            el.replace_with(rule.transform(el, doc))

    # Some sites wrap <pre> in an outer <code>.
    for pre in element.query_selector_all("code > pre"):
        outer = pre.parent_element
        if outer is not None and outer.tag_name == "CODE":
            outer.replace_with(pre)

    _convert_equation_tables(element, doc)
    # LaTeXML hides these with CSS. They repeat the footnote marks.
    for note in element.query_selector_all("span.ltx_note_outer"):
        note.remove()
    # Keep the numbers of cross-references, whose links are removed later.
    for link in element.query_selector_all("a.ltx_ref"):
        if link.query_selector("span.ltx_ref_tag"):
            link.replace_with(link.text_content)

    _remove_empty_tables(element)
    _unwrap_single_column_tables(element)
    for video in element.query_selector_all("video:not([controls])"):
        video.set_attribute("controls", "")
    _convert_lite_youtube(element, doc)
    _merge_adjacent_verso_code_blocks(element)


_LANGUAGE_CLASS = js_re(r"/(?:^|\s)language-([a-z0-9_+-]+)(?:\s|$)/i")
_FINAL_LINE_END = js_re(r"/\r?\n$/")
_BLANK_LINES = js_re(r"/\n{3,}/g")


def _verso_code(node: Node) -> tuple[str, Element] | None:
    """The language and the ``<code>`` of a transformed Verso block."""
    if not isinstance(node, Element) or _tag(node) != "pre" or node.get_attribute("data-verso-code") != "true":
        return None
    if len(node.children) != 1 or _tag(node.children[0]) != "code":
        return None
    code = node.children[0]
    language = (code.get_attribute("data-lang") or "").lower()
    if not language:
        m = _LANGUAGE_CLASS.match(code.get_attribute("class") or "")
        language = m[1].lower() if m else ""
    return language, code


def _merge_adjacent_verso_code_blocks(root: Element) -> None:
    """Merge the many small blocks that Verso emits for one piece of Lean code."""
    blocks = root.query_selector_all('pre[data-verso-code="true"]')
    for container in dict.fromkeys(block.parent_element for block in blocks if block.parent_element):
        children = container.child_nodes
        i = 0
        while i < len(children):
            start = _verso_code(children[i])
            i += 1
            if start is None or start[0] not in ("lean", "lean4"):
                continue
            language, first_code = start
            codes = [first_code]
            merged: list[Node] = []
            while i < len(children):
                if not _is_blank_text(children[i]):
                    block = _verso_code(children[i])
                    if block is None or block[0] != language:
                        break
                    codes.append(block[1])
                merged.append(children[i])
                i += 1
            if len(codes) == 1:
                continue
            text = "\n".join(_FINAL_LINE_END.replace(code.text_content, "") for code in codes)
            first_code.text_content = _BLANK_LINES.replace(text, "\n\n").strip("\n")
            for node in merged:
                node.remove()


# Wrappers


_SEMANTIC_CLASS = js_re(r"/(?:article|main|content|footnote|reference|bibliography)/")


def _has_semantic_class(el: Element) -> bool:
    return _SEMANTIC_CLASS.test(el.class_name.lower())


def _should_preserve_element(el: Element) -> bool:
    if _tag(el) in PRESERVE_ELEMENTS or is_svg_element(el) or el.closest("[data-callout]"):
        return True
    if el.get_attribute("role") in ("article", "main", "navigation", "banner", "contentinfo"):
        return True
    if _has_semantic_class(el):
        return True
    return any(
        _tag(child) in PRESERVE_ELEMENTS or child.get_attribute("role") == "article" or _has_semantic_class(child)
        for child in el.children
    )


def _has_direct_inline_content(el: Element) -> bool:
    """True if ``el`` acts as a paragraph."""
    return any(
        trim(child.data) if isinstance(child, Text) else _tag(child) in INLINE_ELEMENTS for child in el.child_nodes
    )


def _flatten_wrapper(el: Element, root: Element, doc: Document) -> bool:
    """Remove, unwrap or convert one wrapper. True if the tree changed."""
    if el.parent_node is None or _should_preserve_element(el):
        return False
    children = el.children

    if _tag(el) not in ALLOWED_EMPTY_ELEMENTS and not children and not _has_text(el):
        el.remove()
        return True

    if el.parent_node is root and children and not any(_tag(child) in INLINE_ELEMENTS for child in children):
        _unwrap(el)
        return True

    if not _has_direct_inline_content(el):
        _unwrap(el)
        return True

    if all(isinstance(child, Text) or _tag(child) in INLINE_ELEMENTS for child in el.child_nodes) and _has_text(el):
        _convert(el, "p", doc)
        return True

    if len(children) == 1 and _tag(children[0]) in BLOCK_ELEMENTS_SET and not _should_preserve_element(children[0]):
        el.replace_with(children[0])
        return True
    return False


def _wrapper_depth(el: Element) -> int:
    depth = 0
    parent = el.parent_element
    while parent is not None:
        depth += _tag(parent) in BLOCK_ELEMENTS_SET
        parent = parent.parent_element
    return depth


def _flatten_wrapper_elements(element: Element, doc: Document) -> None:
    modified = True
    while modified:
        modified = False
        for el in element.children:
            if _tag(el) in BLOCK_ELEMENTS_SET:
                modified |= _flatten_wrapper(el, element, doc)

        for el in sorted(element.query_selector_all(BLOCK_ELEMENTS_SELECTOR), key=_wrapper_depth, reverse=True):
            modified |= _flatten_wrapper(el, element, doc)

        for el in element.query_selector_all(BLOCK_ELEMENTS_SELECTOR):
            only_paragraphs = bool(el.children) and all(_tag(child) == "p" for child in el.children)
            if only_paragraphs or not (_should_preserve_element(el) or _has_direct_inline_content(el)):
                _unwrap(el)
                modified = True
