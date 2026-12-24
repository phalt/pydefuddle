"""Port of upstream ``src/removals/scoring.ts``. The static methods of ``ContentScorer`` are functions here."""

from pydefuddle._js import js_re, parse_int, trim, utf16
from pydefuddle.constants import BLOCK_ELEMENTS_SELECTOR, FOOTNOTE_INLINE_REFERENCES, FOOTNOTE_LIST_SELECTORS
from pydefuddle.dom import Document, Element
from pydefuddle.types import DebugRemoval
from pydefuddle.utils import count_words, text_preview

_CONTENT_INDICATORS = (
    "admonition",
    "article",
    "content",
    "entry",
    "image",
    "img",
    "font",
    "figure",
    "figcaption",
    "pre",
    "main",
    "post",
    "story",
    "table",
)

_NAVIGATION_INDICATORS = (
    "advertisement",
    r"all\s+rights\s+reserved",
    "banner",
    "cookie",
    "comments",
    "copyright",
    r"follow\s+me",
    r"follow\s+us",
    "footer",
    "header",
    "homepage",
    "login",
    "menu",
    r"more\s+articles",
    r"more\s+like\s+this",
    r"most\s+read",
    "nav",
    "navigation",
    "newsletter",
    "popular",
    "privacy",
    "recommended",
    "register",
    "related",
    "responses",
    "share",
    "sidebar",
    r"sign\s+in",
    r"sign\s+up",
    "signup",
    "social",
    "sponsored",
    "subscribe",
    "terms",
    "trending",
)
_NAVIGATION_INDICATOR_WORDS = [js_re(rf"\b{indicator}\b", "") for indicator in _NAVIGATION_INDICATORS]
_NAVIGATION_HEADING = js_re("|".join(_NAVIGATION_INDICATORS), "i")
_TOC_HEADING = js_re(r"/^(?:table of )?contents$|^on this page$|^in this (?:article|guide|post)$/i")

_SOCIAL_PROFILE = js_re(
    r"\b(linkedin\.com\/(in|company)\/|twitter\.com\/(?!intent\b)\w|x\.com\/(?!intent\b)\w"
    r"|facebook\.com\/(?!share\b)\w|instagram\.com\/\w|threads\.net\/\w|mastodon\.\w)",
    "i",
)
# No leading \b, because text content can join adjacent elements without whitespace.
_DATE = js_re(
    r"(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2}"
    r"|\d{1,2}(?:st|nd|rd|th)?\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*)",
    "i",
)
_BYLINE = js_re(r"/\bBy\s+[A-Z]/")
_CONTENT_DATE = js_re(
    r"\b(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{4}"
    r"|\d{1,2}(?:st|nd|rd|th)?\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*,?\s+\d{4})\b",
    "i",
)
_CONTENT_AUTHOR = js_re(r"/\b(?:by|written by|author:)\s+[A-Za-z\s]+\b/i")
_SENTENCE_PUNCT = js_re(r"/[.?!]/")

# These classes and ids lower the score. They don't remove an element on their own.
_NON_CONTENT_PATTERNS = (
    "advert",
    "ad-",
    "ads",
    "banner",
    "cookie",
    "copyright",
    "footer",
    "header",
    "homepage",
    "menu",
    "nav",
    "newsletter",
    "popular",
    "privacy",
    "recommended",
    "related",
    "rights",
    "share",
    "sidebar",
    "social",
    "sponsored",
    "subscribe",
    "terms",
    "trending",
    "widget",
)

_HEADINGS = "h1, h2, h3, h4, h5, h6"


def _count(element: Element, tag: str) -> int:
    return len(element.get_elements_by_tag_name(tag))


def _link_text_length(links: list[Element]) -> int:
    return sum(len(utf16(link.text_content)) for link in links)


def _is_center_cell(cell: Element) -> bool:
    """True for a cell that is not the first or last one of an old-style layout table."""
    table = cell.closest("table")
    if table is None:
        return False
    class_name = table.class_name.lower()
    is_layout = (
        (parse_int(table.get_attribute("width")) or 0) > 400
        or table.get_attribute("align") == "center"
        or "content" in class_name
        or "article" in class_name
    )
    if not is_layout:
        return False
    cells = table.get_elements_by_tag_name("td")
    return 0 < cells.index(cell) < len(cells) - 1


def score_element(element: Element) -> float:
    text = element.text_content
    words = count_words(text)
    score: float = words
    score += _count(element, "p") * 10
    # Prose has commas, navigation doesn't.
    score += text.count(",")
    score -= _count(element, "img") / (words or 1) * 3

    style = element.get_attribute("style") or ""
    if "float: right" in style or "text-align: right" in style or element.get_attribute("align") == "right":
        score += 5

    if _CONTENT_DATE.test(text):
        score += 10
    if _CONTENT_AUTHOR.test(text):
        score += 10

    class_name = element.class_name.lower()
    if "content" in class_name or "article" in class_name or "post" in class_name:
        score += 15

    if element.query_selector(FOOTNOTE_INLINE_REFERENCES):
        score += 10
    if element.query_selector(FOOTNOTE_LIST_SELECTORS):
        score += 10

    score -= _count(element, "table") * 5
    if element.tag_name.lower() == "td" and _is_center_cell(element):
        score += 10

    # The cap keeps link-heavy content such as blog index pages in the running.
    link_text_length = _link_text_length(element.get_elements_by_tag_name("a"))
    return score * (1 - min(link_text_length / (len(utf16(text)) or 1), 0.5))


def find_best_element(elements: list[Element], min_score: float = 50) -> Element | None:
    best_element: Element | None = None
    best_score: float = 0
    for element in elements:
        score = score_element(element)
        if score > best_score:
            best_score = score
            best_element = element
    return best_element if best_score > min_score else None


def score_and_remove(
    doc: Document,
    debug: bool = False,
    debug_removals: list[DebugRemoval] | None = None,
    main_content: Element | None = None,
) -> None:
    """Remove blocks that are likely not content."""
    to_remove: list[tuple[Element, int]] = []
    for element in doc.query_selector_all(BLOCK_ELEMENTS_SELECTOR):
        if main_content is not None and element.contains(main_content):
            continue
        # A table is scored as a whole. Removing single cells leaves it malformed.
        if element.closest("pre, [data-defuddle], td, th"):
            continue
        if _is_likely_content(element):
            continue
        score = _score_non_content_block(element)
        if score < 0:
            to_remove.append((element, score))

    for element, score in to_remove:
        if debug and debug_removals is not None:
            debug_removals.append(DebugRemoval("scoreAndRemove", reason=f"score: {score}", text=text_preview(element)))
        element.remove()


def _has_navigation_heading(element: Element) -> bool:
    """True if a heading names a section such as "Related articles", and no h1 gives a real title.

    An h1 marks an article wrapper. A "Comments" section inside it is scored as its own block.
    """
    found = False
    for heading in element.query_selector_all(_HEADINGS):
        text = trim(heading.text_content.lower())
        if _NAVIGATION_HEADING.test(text):
            found = True
        elif text and heading.tag_name.lower() == "h1":
            return False
    return found


def _has_social_profile_link(links: list[Element]) -> bool:
    return any(_SOCIAL_PROFILE.test((link.get_attribute("href") or "").lower()) for link in links)


def _is_likely_content(element: Element) -> bool:
    if element.get_attribute("role") in ("article", "main", "contentinfo"):
        return True
    class_name = element.class_name.lower()
    id_ = element.id.lower()
    if any(indicator in class_name or indicator in id_ for indicator in _CONTENT_INDICATORS):
        return True
    if element.query_selector("pre, table, figure, picture"):
        return True

    text = element.text_content
    words = count_words(text)

    # Page builders wrap section headings in elements with classes such as "widget".
    heading = element.query_selector(_HEADINGS)
    if heading is not None:
        heading_text = trim(heading.text_content)
        if heading_text and heading_text == trim(text):
            lower = heading_text.lower()
            if not _NAVIGATION_HEADING.test(lower) and not _TOC_HEADING.test(lower):
                return True

    links = element.get_elements_by_tag_name("a")
    link_density = len(links) / (words or 1)
    # Elements with 1000 words or more are likely page wrappers.
    if words < 1000 and (words < 200 or link_density > 0.2) and _has_navigation_heading(element):
        return False
    if _is_card_grid(element, words):
        return False
    # Short blocks with social profile links are author bios or social widgets.
    if words < 80 and _has_social_profile_link(links):
        return False

    if words > 100:
        return True
    if words > 30 and element.query_selector("p, li"):
        return True
    # Transcripts can hold prose in div and span elements only.
    return words >= 10 and link_density < 0.1 and _SENTENCE_PUNCT.test(text)


def _score_non_content_block(element: Element) -> int:
    """A negative score if the block is likely not content."""
    if element.closest(FOOTNOTE_LIST_SELECTORS) or element.query_selector(FOOTNOTE_LIST_SELECTORS):
        return 0
    text = element.text_content
    words = count_words(text)
    if words < 3:
        return 0

    score = text.count(",")
    text_lower = text.lower()
    score -= 10 * sum(regex.test(text_lower) for regex in _NAVIGATION_INDICATOR_WORDS)

    links = element.get_elements_by_tag_name("a")
    if len(links) / words > 0.5:
        score -= 15
    # A single link can wrap a whole content paragraph, so require more than one.
    if len(links) > 1 and words < 80 and _link_text_length(links) / len(utf16(text)) > 0.8:
        score -= 15

    lists = _count(element, "ul") + _count(element, "ol")
    if lists > 0 and len(links) > lists * 3:
        score -= 10
    if words < 80 and _has_social_profile_link(links):
        score -= 15
    if words < 15 and _BYLINE.test(text) and _DATE.test(text):
        score -= 10
    if _is_card_grid(element, words):
        score -= 15

    class_name = element.class_name.lower()
    id_ = element.id.lower()
    score -= 8 * sum(pattern in class_name or pattern in id_ for pattern in _NON_CONTENT_PATTERNS)
    return score


def _is_card_grid(element: Element, words: int) -> bool:
    """True for blocks with 3 or more headings and 2 or more images, but little prose per heading."""
    if words < 3 or words >= 500:
        return False
    headings = element.query_selector_all("h2, h3, h4")
    if len(headings) < 3 or len(element.query_selector_all("img")) < 2:
        return False
    heading_words = sum(count_words(h.text_content) for h in headings)
    return (words - heading_words) / len(headings) < 20
