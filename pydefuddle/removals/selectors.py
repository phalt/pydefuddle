"""Port of upstream ``src/removals/selectors.ts``."""

from collections.abc import Callable

from pydefuddle._js import js_re, trim
from pydefuddle.constants import (
    EXACT_SELECTORS_JOINED,
    FOOTNOTE_LIST_SELECTORS,
    HIDDEN_EXACT_SELECTOR,
    HIDDEN_EXACT_SKIP_SELECTOR,
    INLINE_ELEMENTS,
    PARTIAL_SELECTORS,
    PARTIAL_SELECTORS_ANCHORED_REGEX,
    PARTIAL_SELECTORS_REGEX,
    TEST_ATTRIBUTES_SELECTOR,
)
from pydefuddle.dom import Document, Element, Node, Text
from pydefuddle.types import DebugRemoval
from pydefuddle.utils import text_preview
from pydefuddle.utils.dom import has_responsive_show_class

_HEADINGS = "h1, h2, h3, h4, h5, h6"
_SCREEN_READER_LINK_TEXT_SELECTOR = ", ".join(
    f'a [class*="{name}"]' for name in ("sr-only", "visually-hidden", "screen-reader-text")
)
_LINK_ANNOTATION = js_re(
    r"^[\s,(–-]*(?:(?:link )?opens in (?:a )?new (?:window|tab)|new (?:window|tab)"
    r"|external(?: link| site| website)?)[\s).]*$",
    "i",
)
_LEVEL_CLASS = js_re(r"/\blevel\d+\b/i")
_NOT_SLUG = js_re(r"/[^\p{L}\p{N}]+/gu")
_OUTER_DASHES = js_re(r"/^-+|-+$/g")
_HEADING_TAG = js_re(r"/^H[1-6]$/")
_ARBITRARY_VALUE = js_re(r"/\[[^\]]*\]/g")
_ID_DELIMITER = js_re(r"/[\s_\-:.]/")
_LABEL_ATTRIBUTES = ("data-component", "data-test", "data-testid", "data-test-id", "data-qa", "data-cy")


def _is_table_cell_or_row(el: Element) -> bool:
    """True in tables with header structure. Layout tables put clutter in cells too."""
    if el.tag_name not in ("TR", "TD", "TH"):
        return False
    table = el.closest("table")
    return table is not None and bool(
        table.query_selector(":scope > caption, :scope > thead, :scope > tr > th, :scope > tbody > tr > th")
    )


def _is_inside_code_table(el: Element) -> bool:
    table = el.closest("table")
    return table is not None and table.query_selector("pre") is not None


def _is_level_section_heading_id(el: Element, id_: str) -> bool:
    if el.tag_name != "SECTION" or not id_ or not _LEVEL_CLASS.test(el.class_name):
        return False
    if id_.startswith("sec-"):
        return True
    heading = el.query_selector(_HEADINGS)
    if heading is None:
        return False
    slug = _OUTER_DASHES.replace(_NOT_SLUG.replace(heading.text_content.lower(), "-"), "")
    return bool(slug) and (id_ == slug or slug.endswith("-" + id_))


def _should_remove_exact(el: Element, skip_hidden_exact_selectors: bool) -> bool:
    is_hidden = el.matches(HIDDEN_EXACT_SELECTOR)
    if skip_hidden_exact_selectors:
        role = (el.get_attribute("role") or "").lower()
        if is_hidden or (role == "dialog" and el.closest(HIDDEN_EXACT_SKIP_SELECTOR)):
            return False
    if el.closest("pre, code"):
        return False
    # Keep table cells unless they are hidden or in a code block table, such as Hexo's td.gutter.
    if not is_hidden and _is_table_cell_or_row(el) and not _is_inside_code_table(el):
        return False
    return not (is_hidden and has_responsive_show_class(el.class_name))


def _match_partial(el: Element) -> tuple[str, bool] | None:
    """The attribute text that matches a partial selector, and whether a substring match is enough."""
    if el.closest("[data-defuddle]"):
        return None
    # Class names on code name the language or the syntax, not a part of the page.
    if el.closest("code, pre") or el.query_selector("pre"):
        return None
    if _is_table_cell_or_row(el) and not _is_inside_code_table(el):
        return None

    # Tailwind arbitrary values hold CSS, not labels.
    class_name = _ARBITRARY_VALUE.replace(el.class_name, "")
    # Heading ids are slugs, and test ids such as "article-header" give false positives.
    is_heading = _HEADING_TAG.test(el.tag_name)
    if is_heading:
        attrs = class_name.lower()
    else:
        attrs = " ".join([class_name, *(el.get_attribute(name) or "" for name in _LABEL_ATTRIBUTES)]).lower()
    if trim(attrs) and PARTIAL_SELECTORS_REGEX.test(attrs):
        return attrs, True

    # Inline elements in paragraphs can anchor terms, such as "term-related-claim".
    if is_heading or not el.id or (el.tag_name.lower() in INLINE_ELEMENTS and el.closest("p")):
        return None
    id_ = el.id.lower()
    if _is_level_section_heading_id(el, id_):
        return None
    # An id without a delimiter is usually an anchor made of heading words, such as
    # "loopsandfeedback", so it must equal a partial selector.
    has_delimiter = _ID_DELIMITER.test(id_)
    regex = PARTIAL_SELECTORS_REGEX if has_delimiter else PARTIAL_SELECTORS_ANCHORED_REGEX
    return (id_, has_delimiter) if regex.test(id_) else None


def _find_partial_selector(text: str, substring: bool) -> str:
    template = "{}" if substring else "^(?:{})$"
    return next((p for p in PARTIAL_SELECTORS if js_re(template.format(p), "i").test(text)))


def _has_visible_text(node: Node, is_hidden: Callable[[Element], bool]) -> bool:
    stack = [node]
    while stack:
        for child in stack.pop().child_nodes:
            if isinstance(child, Text):
                if trim(child.data):
                    return True
            elif isinstance(child, Element) and not is_hidden(child):
                stack.append(child)
    return False


def _select_all(selector: str, *roots: Node | None) -> dict[Element, None]:
    return dict.fromkeys(el for root in roots if root is not None for el in root.query_selector_all(selector))


def _is_protected(el: Element, main_content: Element | None) -> bool:
    if main_content is not None and el.contains(main_content):
        return True
    # The heading transform handles anchor links in headings.
    if el.tag_name == "A" and el.closest(_HEADINGS):
        return True
    if el.matches(FOOTNOTE_LIST_SELECTORS) or el.query_selector(FOOTNOTE_LIST_SELECTORS):
        return True
    parent = el.parent_element
    if parent is not None and parent.matches(FOOTNOTE_LIST_SELECTORS):
        return True
    return "footnote-backref" in el.class_list and el.closest("#footnotes") is not None


def _unwrap_button(button: Element) -> bool:
    """Keep the media or the inline text of a button. True if the button is gone."""
    media = button.query_selector_all("img, picture, video")
    if media:
        parent = button.parent_element
        if parent is not None:
            for el in media:
                parent.insert_before(el, button)
            button.remove()
        return True
    if button.closest(f"p, li, td, th, span, {_HEADINGS}"):
        button.replace_with(*button.child_nodes)
        return True
    return False


def remove_by_selector(
    doc: Document,
    debug: bool,
    remove_exact: bool = True,
    remove_partial: bool = True,
    main_content: Element | None = None,
    debug_removals: list[DebugRemoval] | None = None,
    skip_hidden_exact_selectors: bool = False,
) -> None:
    # Each element with its debug selector. ``None`` means an exact match.
    to_remove: dict[Element, str | None] = {}

    if remove_exact:
        for el in doc.query_selector_all(EXACT_SELECTORS_JOINED):
            if _should_remove_exact(el, skip_hidden_exact_selectors):
                to_remove[el] = None

    if remove_partial:
        for el in _select_all(TEST_ATTRIBUTES_SELECTOR, doc, main_content):
            if el not in to_remove and (match := _match_partial(el)):
                to_remove[el] = _find_partial_selector(*match) if debug else ""

        # Screen-reader text is content, except annotations such as "opens in a new window" on
        # links with visible text of their own.
        annotations = _select_all(_SCREEN_READER_LINK_TEXT_SELECTOR, doc, main_content)
        for el in annotations:
            link = el.closest("a")
            if (
                link is not None
                and el not in to_remove
                and not el.closest("code, pre, [data-defuddle]")
                and _LINK_ANNOTATION.test(el.text_content)
                and _has_visible_text(link, lambda child: child in annotations or child in to_remove)
            ):
                to_remove[el] = "screen-reader link text"

    for el, selector in to_remove.items():
        if _is_protected(el, main_content) or (el.tag_name == "BUTTON" and _unwrap_button(el)):
            continue
        if debug and debug_removals is not None:
            debug_removals.append(
                DebugRemoval(
                    "removeBySelector",
                    selector="exact" if selector is None else selector,
                    reason="exact selector match" if selector is None else f"partial match: {selector}",
                    text=text_preview(el),
                )
            )
        el.remove()
