"""Port of upstream ``src/content-boundary.ts``."""

from pydefuddle._js import js_re, trim, utf16
from pydefuddle.dom import Element, Node
from pydefuddle.utils import count_words, normalize_text
from pydefuddle.utils.dom import is_node_before

_DATE = js_re(
    r"(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2}"
    r"|\d{1,2}(?:st|nd|rd|th)?\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
    r"|\d{4}[-/]\d{1,2}[-/]\d{1,2})",
    "i",
)
_BYLINE = js_re(r"/^by\s+\S/i")
_SENTENCE_PUNCT = js_re(r"/[.!?]/")
_HIDDEN_CLASS = js_re(r"/\b(?:isHidden(?:-[A-Za-z0-9_]+)?|is-hidden)\b/")

_CANDIDATE_TAGS = frozenset(["P", "DIV", "SECTION", "ARTICLE", "BLOCKQUOTE", "FONT"])
# A wrapper can qualify through the text of the paragraph inside it, so leaves win over containers.
_LEAF_CANDIDATE_TAGS = frozenset(["P", "BLOCKQUOTE", "FONT"])

_DIALOG_SELECTOR = '[role="dialog"], [role="alertdialog"]'
_SKIP_ANCESTOR_SELECTOR = f"aside, nav, header, footer, form, {_DIALOG_SELECTOR}"
_PROSE_MIN_WORDS = 7


def _find_title_element(main_content: Element, title: str) -> Element | None:
    normalized_title = normalize_text(title)
    if not normalized_title:
        return None
    headings = main_content.query_selector_all("h1, h2")
    return next((h for h in headings if normalize_text(h.text_content) == normalized_title), None)


def _is_prose_block(el: Element) -> bool:
    if el.tag_name not in _CANDIDATE_TAGS:
        return False
    if el.closest(_SKIP_ANCESTOR_SELECTOR) or _HIDDEN_CLASS.test(el.class_name):
        return False
    text = trim(el.text_content)
    if not text:
        return False
    words = count_words(text)
    if words < _PROSE_MIN_WORDS or not _SENTENCE_PUNCT.test(text):
        return False
    # Real prose that starts with "By", such as "By the residue theorem", is longer than a byline.
    if words < 15 and _BYLINE.test(text):
        return False
    if words < 20 and _DATE.test(text):
        return False
    # The text of dialogs, scripts and styles would count as prose here.
    if el.query_selector(f"{_DIALOG_SELECTOR}, script, style"):
        return False
    if sum(len(utf16(a.text_content)) for a in el.query_selector_all("a")) > len(utf16(text)) * 0.7:
        return False
    # Cookie banners and button groups can have enough words, but no paragraph.
    return el.tag_name != "DIV" or el.query_selector("p") is not None


def find_content_start(main_content: Element, title: str) -> Element | None:
    """The first prose block after the page title, or ``None`` for no signal."""
    start = _find_title_element(main_content, title)
    nodes = main_content.descendants()
    if start is not None:
        for node in nodes:
            if node is start:
                break

    container_hit: Element | None = None
    for node in nodes:
        if not isinstance(node, Element):
            continue
        is_leaf = node.tag_name in _LEAF_CANDIDATE_TAGS
        if (is_leaf or container_hit is None) and _is_prose_block(node):
            if is_leaf:
                return node
            container_hit = node

    if container_hit is not None:
        # Drill down while exactly one child qualifies, to find the most specific block.
        while True:
            qualifying = [child for child in container_hit.children if _is_prose_block(child)]
            if len(qualifying) != 1:
                return container_hit
            container_hit = qualifying[0]

    # The title can also come after the article text.
    return find_content_start(main_content, "") if start is not None else None


def is_above_content_start(el: Node, boundary: Element | None) -> bool:
    return boundary is not None and is_node_before(el, boundary)
