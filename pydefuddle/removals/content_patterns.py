"""Port of upstream ``src/removals/content-patterns.ts``."""

from collections.abc import Iterable
from dataclasses import dataclass

from pydefuddle._js import js_re, trim, utf16
from pydefuddle._url import URL, InvalidURL, parse_url
from pydefuddle.constants import CONTENT_ELEMENT_SELECTOR
from pydefuddle.content_boundary import find_content_start, is_above_content_start
from pydefuddle.dom import Element
from pydefuddle.types import DebugRemoval
from pydefuddle.utils import count_words, normalize_text, text_preview, trimmed_text
from pydefuddle.utils.dom import is_node_before

_DATE = js_re(
    r"(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2}"
    r"|\d{1,2}(?:st|nd|rd|th)?\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
    r"|\d{4}[-/]\d{1,2}[-/]\d{1,2})",
    "i",
)
_RELATIVE_TIME = js_re(r"/\b\d+\s+(?:second|minute|hour|day|week|month|year)s?\s+ago\b/i")
_READ_TIME = js_re(
    r"/\d+\s*min(?:ute)?s?\s+read\b|(?:read(?:ing)?\s+time)\s*:?\s*\d+\s*min(?:ute)?s?\b/i",
)
_STARTS_UPPERCASE = js_re(r"/^\p{Lu}/u")
_STARTS_WITH_BY = js_re(r"/^(?:posted\s+)?by\s+\S/i")
_METADATA_LABEL = js_re(r"/^(?:date|published|updated|posted|from|to|subject)\s*:/i")
_BOILERPLATE = [
    js_re(r"/^This (?:article|story|piece) (?:appeared|was published|originally appeared) in\b/i"),
    js_re(r"/^A version of this (?:article|story) (?:appeared|was published) in\b/i"),
    js_re(r"/^Originally (?:published|appeared) (?:in|on|at)\b/i"),
    js_re(r"/^Any re-?use permitted\b/i"),
    js_re(r"/^©\s*(?:Copyright\s+)?\d{4}/i"),
    js_re(r"/^Comments$/i"),
    js_re(r"/^Leave a (?:comment|reply)$/i"),
    js_re(r"/^Loading\.{3}$/"),
    js_re(r"/^Affiliate links\b.*\b(?:earn|commission)/i"),
    js_re(r"/\bRead our Comment Policy\b/i"),
    js_re(r"/^Thank you for (?:being part of|joining) our community\b/i"),
]
_NEWSLETTER = js_re(
    r"\bsubscribe\b[\s\S]{0,40}\bnewsletter\b|\bnewsletter\b[\s\S]{0,40}\bsubscribe\b"
    r"|\bsign[- ]up\b[\s\S]{0,80}\b(?:newsletter|email alert)"
    r"|\b(?:don[\u2019']?t (?:want to )?miss|never miss)\b[\s\S]{0,80}\b"
    r"(?:latest|best|exclusive|reports?|updates?|source)",
    "i",
)
_SOCIAL_COUNTER = js_re(r"/^\d+\s+(?:Likes?|Comments?|Shares?|Retweets?|Reposts?|Restacks?)$/i")
_TIMEZONE_WIDGET = js_re(r"/^current time in$/i")
_PINNED_LABEL = js_re(r"/^pinned$/i")
_AUTHOR_CONTACT_LABEL = js_re(r"/^(?:written by|(?:author|contact|reporter|correspondent)s?)$/i")
_SHARE_AUTHOR_LABEL = js_re(r"/^(?:share|follow|authors?|written\s+by)$/i")
_EMAIL = js_re(r"/[\w.-]+@[\w.-]+\.\w+/")
_PHONE = js_re(r"/\(?\d{3}\)?[\s.‑–-]?\d{3}[\s.‑–-]?\d{4}/")
_HEADING_TAG = js_re(r"/^H[1-6]$/")
_RELATED_HEADING = js_re(
    r"^(?:related (?:posts?|articles?|content|stories|reads?|reading)"
    r"|you (?:might|may|could) (?:also )?(?:like|enjoy|be interested in)|read (?:next|more|also)|further reading"
    r"|see also|more (?:from .*|from|articles?|posts?|like this)|more to (?:read|explore)|explore more"
    r"|about (?:the )?author|latest (?:news|events?|posts?|articles?|stories)"
    r"(?:\s*[&+]\s*(?:news|events?|posts?|articles?|stories))?)$",
    "i",
)
# These headings are never real content, so they can go even as direct children.
_CTA_HEADING = js_re(
    r"^(?:subscribe|sign up|follow us|share this|stay (?:updated|connected)|join (?:us|our)"
    r"|search (?:the |our )?(?:site|blog|archives?|newsroom|website|catalog|store|shop|database))$",
    "i",
)
_RELATED_INTRO = js_re(r"/^for more (?:on|about)\b/i")
_LISTEN_WIDGET = js_re(r"/\blisten\s+to\s+(?:this\s+)?(?:article|story|post|episode|podcast)\b/i")
_TOC_HEADING = js_re(r"/^(?:table of )?contents$|^on this page$|^in this (?:article|guide|post)$/i")
_SHALLOW_PATH = js_re(r"/^\/[a-zA-Z0-9_-]+\/?$/")
_PARENT_INDEX = js_re(r"/^index\.(html?|php)$/i")
_LAST_SEGMENT = js_re(r"/\/[^/]*$/")
_WWW = js_re(r"/^www\./")
_SPACES = js_re(r"/\s+/g")
_CAMEL_CASE = js_re(r"/([a-z])([A-Z])/g")
_SENTENCE_PUNCT = js_re(r"/[.!?]/")
_SENTENCE_END = js_re(r"/[.!?]$/")
_SENTENCE_BREAK = js_re(r"/[.!?]\s/")
_DATE_SEPARATORS = js_re(r"/[,\s/\-]+/g")

_DATE_STRIP = [
    js_re(
        r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?"
        r"|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b",
        "gi",
    ),
    js_re(
        r"\b(?:Mon(?:day)?|Tue(?:s(?:day)?)?|Wed(?:nesday)?|Thu(?:rs(?:day)?)?|Fri(?:day)?|Sat(?:urday)?|Sun(?:day)?)\b",
        "gi",
    ),
    js_re(r"/\b\d+(?:st|nd|rd|th)?\b/g"),
    js_re(r"/\d{4}[-/]\d{1,2}[-/]\d{1,2}/g"),
]
_READ_TIME_STRIP = [
    *_DATE_STRIP,
    js_re(r"/\bmin(?:ute)?s?\b/gi"),
    js_re(r"/\bread(?:ing)?\b/gi"),
    js_re(r"/\btime\b/gi"),
    js_re(r"/\bestimated\b/gi"),
    js_re(r"/[/|·•—–\-,:.\s]+/g"),
]
# Keeps spaces, so that the words of a name can be split.
_BYLINE_STRIP = [*_DATE_STRIP, js_re(r"/\bby\b/gi"), js_re(r"/[/|·•—–\-,]+/g")]

_HEADINGS = "h1, h2, h3, h4, h5, h6"
_BLOCKS = "p, div, section, article"
# Author avatars are common in metadata widgets.
_CONTENT_ELEMENT_NO_IMG_SELECTOR = CONTENT_ELEMENT_SELECTOR.replace("img, picture, ", "", 1)


@dataclass
class _Remover:
    """Removes elements, and records why when ``removals`` is set."""

    removals: list[DebugRemoval] | None

    def record(self, el: Element, reason: str, step: str = "removeByContentPattern") -> None:
        if self.removals is not None:
            self.removals.append(DebugRemoval(step, reason=reason, text=text_preview(el)))

    def remove(self, el: Element, reason: str) -> None:
        self.record(el, reason)
        el.remove()

    def remove_following_siblings(self, el: Element) -> None:
        sibling = el.next_element_sibling
        while sibling is not None:
            following = sibling.next_element_sibling
            if sibling.id != "footnotes":
                self.remove(sibling, "trailing non-content")
            sibling = following

    def remove_with_following(self, el: Element) -> None:
        self.remove_following_siblings(el)
        self.remove(el, "boilerplate text")

    def remove_to_end(self, target: Element, main_content: Element) -> None:
        """Remove ``target`` and all that follows it in ``main_content``."""
        ancestors = []
        ancestor = target.parent_element
        while ancestor is not None and ancestor is not main_content:
            ancestors.append(ancestor)
            ancestor = ancestor.parent_element
        self.remove_with_following(target)
        for ancestor in ancestors:
            self.remove_following_siblings(ancestor)


class _ContentText:
    """The text of the main content at one point in time, to locate elements by their text."""

    def __init__(self, main_content: Element):
        self.text = utf16(main_content.text_content)

    def __len__(self) -> int:
        return len(self.text)

    def find(self, text: str) -> int:
        return self.text.find(utf16(text))

    def distance_from_end(self, text: str, position: int) -> int:
        return len(self.text) - (position + len(utf16(text)))


# Text and structure


def _wrapping_parent(el: Element, main_content: Element) -> Element | None:
    """The parent, or ``None`` at the top level of ``main_content``."""
    parent = el.parent_element
    return None if parent is main_content else parent


def _is_or_contains_heading(el: Element) -> bool:
    return _HEADING_TAG.test(el.tag_name) or el.query_selector(_HEADINGS) is not None


def _trimmed_length(elements: Iterable[Element]) -> int:
    return sum(len(utf16(trimmed_text(el))) for el in elements)


def _is_newsletter_element(el: Element, max_words: int) -> bool:
    text = trimmed_text(el)
    if not 2 <= count_words(text) <= max_words or el.query_selector(CONTENT_ELEMENT_SELECTOR):
        return False
    # Text content can join the texts of adjacent elements without a space.
    normalized = _CAMEL_CASE.replace(text, "$1 $2").replace("\u2018", "'").replace("\u2019", "'")
    return _NEWSLETTER.test(normalized)


def _has_following_prose(el: Element, min_words: int = 25) -> bool:
    """True if ``el`` is in the middle of an article and not after it."""
    sibling = el.next_element_sibling
    while sibling is not None:
        paragraphs = [sibling] if sibling.tag_name == "P" else []
        paragraphs += sibling.query_selector_all("p")
        if any(count_words(p.text_content) >= min_words for p in paragraphs):
            return True
        sibling = sibling.next_element_sibling
    return False


def _preceding_prose_words(el: Element, main_content: Element) -> int:
    """Words of prose before ``el``, for elements with no text to locate in the content."""
    words = 0
    node: Element | None = el
    while node is not None and node is not main_content:
        sibling = node.previous_element_sibling
        while sibling is not None:
            paragraphs = [sibling] if sibling.tag_name == "P" else sibling.query_selector_all("p")
            words += sum(count_words(p.text_content) for p in paragraphs)
            sibling = sibling.previous_element_sibling
        node = node.parent_element
    return words


def _walk_up_to_wrapper(el: Element, text: str, main_content: Element) -> Element:
    while (parent := _wrapping_parent(el, main_content)) is not None and trimmed_text(parent) == text:
        el = parent
    return el


def _walk_up_only_child(el: Element, main_content: Element) -> Element:
    while (parent := _wrapping_parent(el, main_content)) is not None and parent.child_element_count == 1:
        el = parent
    return el


def _walk_up_to_word_limit(el: Element, main_content: Element, max_words: int) -> Element:
    while (parent := _wrapping_parent(el, main_content)) is not None:
        if count_words(trimmed_text(parent)) > max_words:
            break
        el = parent
    return el


def _walk_up_isolated(el: Element, main_content: Element) -> Element:
    """The highest ancestor with at most 10 words before it at each level."""
    while (parent := _wrapping_parent(el, main_content)) is not None:
        preceding_words = 0
        sibling = el.previous_element_sibling
        while sibling is not None and preceding_words <= 10:
            preceding_words += count_words(sibling.text_content)
            sibling = sibling.previous_element_sibling
        if preceding_words > 10:
            break
        el = parent
    return el


def _is_labeled_metadata(el: Element, main_content: Element) -> bool:
    """True if ``el`` is in a labeled row, such as "Published: March 4". The row is kept as a whole."""
    current: Element | None = el
    while current is not None and current is not main_content:
        text = trimmed_text(current)
        if count_words(text) > 15:
            return False
        if _METADATA_LABEL.test(text):
            return True
        current = current.parent_element
    return False


def _host(url: URL) -> str:
    return _WWW.replace(url.hostname or "", "")


def _try_parse_url(text: str, base: URL | None = None) -> URL | None:
    try:
        return parse_url(text, base)
    except InvalidURL:
        return None


# Removal steps, in the order they run


def remove_eyebrow_label(main_content: Element, debug: bool, debug_removals: list[DebugRemoval] | None = None) -> None:
    """Remove a short category label just before the first heading, such as "Announcements".

    Runs before selector removal, which can remove the h1.
    """
    current = main_content.query_selector("h1") or main_content.query_selector("h2")
    if current is None:
        return
    while current.previous_element_sibling is None and (parent := _wrapping_parent(current, main_content)) is not None:
        current = parent
    label = current.previous_element_sibling
    if label is None:
        return

    text = trimmed_text(label)
    if not 1 <= count_words(text) <= 6 or len(utf16(text)) > 40:
        return
    if _SENTENCE_PUNCT.test(text) or _DATE.test(text):
        return
    if label.query_selector(
        "img, picture, video, iframe, figure, table, pre, code, time, [datetime], "
        "h1, h2, h3, h4, h5, h6, ul, ol, blockquote"
    ):
        return
    _Remover(debug_removals if debug else None).record(label, "eyebrow label", step="removeEyebrowLabel")
    label.remove()


def _is_breadcrumb_list(list_: Element) -> bool:
    """True for a short list of internal links with one to a shallow path, such as /blog."""
    items = list_.query_selector_all("li")
    links = list_.query_selector_all("a")
    if not 2 <= len(items) <= 8 or not 1 <= len(links) < len(items):
        return False
    if list_.query_selector("img, p, figure, blockquote"):
        return False
    if any(count_words(item.text_content) > 8 for item in items):
        return False

    has_breadcrumb_link = False
    for link in links:
        href = link.get_attribute("href") or ""
        if href.startswith(("http", "//")):
            return False
        if href == "/" or _SHALLOW_PATH.test(href):
            has_breadcrumb_link = True
        if len([word for word in _SPACES.split(link.text_content) if word]) > 5:
            return False
    return has_breadcrumb_link


def _remove_breadcrumb_list(main_content: Element, remover: _Remover) -> None:
    first_list = main_content.query_selector("ul, ol")
    if first_list is not None and _is_breadcrumb_list(first_list):
        remover.remove(_walk_up_only_child(first_list, main_content), "breadcrumb navigation list")


def _remove_banner_links(main_content: Element, remover: _Remover) -> None:
    """Remove block links above the first h1, such as "You're Invited: ..."."""
    first_h1 = main_content.query_selector("h1")
    if first_h1 is None:
        return
    for link in main_content.query_selector_all("a[href]"):
        if not is_node_before(link, first_h1):
            continue
        if not link.query_selector("div") or link.query_selector("img, picture, video"):
            continue
        text = trimmed_text(link)
        if count_words(text) <= 25 and not _SENTENCE_BREAK.test(text):
            remover.remove(link, "promotional banner link")


def _hero_prose_words(block: Element) -> int:
    """Words that are not in headings, dates or labelled elements."""
    metadata: list[Element] = []
    for el in block.query_selector_all("h1, h2, h3, time, [aria-label]"):
        if not any(existing.contains(el) for existing in metadata):
            metadata.append(el)
    return count_words(trimmed_text(block)) - sum(count_words(el.text_content) for el in metadata)


def _remove_hero_header(main_content: Element, content_start: Element | None, remover: _Remover) -> None:
    """Remove the block that wraps the title, date, byline and hero image.

    Other steps remove the metadata only, which would leave the hero image behind.
    """
    for time in main_content.query_selector_all("time"):
        if not is_above_content_start(time, content_start):
            continue
        best_block: Element | None = None
        current = time.parent_element
        while current is not None and current is not main_content:
            if current.query_selector("h1, h2"):
                if _hero_prose_words(current) >= 30:
                    break
                best_block = current
            current = current.parent_element
        if best_block is not None:
            remover.remove(best_block, "hero header block")
            return


def _remove_audio_players(main_content: Element, content_start: Element | None, remover: _Remover) -> None:
    """Remove "Listen to this article" widgets, and short players above the content."""
    for media in main_content.query_selector_all("audio, video"):
        if media.parent_node is None:
            continue
        if not media.get_attribute("src") and not media.query_selector("source"):
            continue
        container = _walk_up_to_word_limit(media, main_content, 25)
        text = trimmed_text(container)
        if _LISTEN_WIDGET.test(text) or (is_above_content_start(container, content_start) and count_words(text) <= 25):
            remover.remove(container, "audio player widget")


def _is_same_page_anchor(href: str, page_url: URL | None) -> bool:
    if href.startswith("#"):
        return True
    if page_url is None or "#" not in href:
        return False
    resolved = _try_parse_url(href, page_url)
    return (
        resolved is not None
        and resolved.pathname == page_url.pathname
        and (resolved.hostname or "") == (page_url.hostname or "")
    )


def _remove_table_of_contents(
    main_content: Element, content: _ContentText, page_url: URL | None, remover: _Remover
) -> None:
    for list_ in main_content.query_selector_all("ul, ol"):
        if list_.closest("#footnotes"):
            continue
        position = content.text.find(utf16(trimmed_text(list_))[:60])
        if position < 0 or position > len(content) * 0.3:
            continue
        links = list_.query_selector_all("a[href]")
        if len(links) < 3 or list_.query_selector(CONTENT_ELEMENT_SELECTOR):
            continue
        anchors = sum(_is_same_page_anchor(link.get_attribute("href") or "", page_url) for link in links)
        if anchors < 3 or anchors / len(links) < 0.8:
            continue

        target = _walk_up_only_child(list_, main_content)
        heading = target.previous_element_sibling
        if heading is not None and _HEADING_TAG.test(heading.tag_name) and _TOC_HEADING.test(trimmed_text(heading)):
            remover.remove(heading, "table of contents heading")
        neighbors = (target.previous_element_sibling, target.next_element_sibling)
        remover.remove(target, "table of contents")
        for neighbor in neighbors:
            if neighbor is not None and neighbor.tag_name == "HR":
                neighbor.remove()
        return


def _is_category_badge(el: Element, text: str) -> bool:
    if not el.query_selector("img"):
        return False
    links = el.query_selector_all("a[href]")
    return bool(links) and _trimmed_length(links) / len(utf16(text)) >= 0.8


def _strip_all(text: str, patterns: list) -> str:
    for pattern in patterns:
        text = pattern.replace(text, "")
    return text


def _is_name_only(text: str) -> bool:
    words = [word for word in _SPACES.split(text) if word]
    return 1 <= len(words) <= 4 and all(_STARTS_UPPERCASE.test(word) for word in words)


def _remove_short_metadata(
    main_content: Element,
    content: _ContentText,
    content_start: Element | None,
    title: str,
    description: str,
    remover: _Remover,
) -> None:
    """Remove bylines, dates, read times, badges and repeated titles, mostly above the content."""
    duplicates = [
        (normalize_text(title), "duplicate title"),
        (normalize_text(description), "duplicate description"),
    ]
    byline_found = False
    author_date_found = False

    for el in main_content.query_selector_all("p, span, div, time"):
        if el.parent_node is None:
            continue
        text = trimmed_text(el)
        words = count_words(text)
        if words > 15 or words == 0 or el.closest("pre, code"):
            continue
        has_date = _DATE.test(text)
        if has_date and _is_labeled_metadata(el, main_content):
            continue

        if _TIMEZONE_WIDGET.test(text) and content.find(text) <= 300:
            # The container also holds the timezone entries.
            remover.remove(_wrapping_parent(el, main_content) or el, "timezone widget")
            continue
        if words == 1 and _PINNED_LABEL.test(text):
            remover.remove(el, "pinned label")
            continue

        is_pre_content = is_above_content_start(el, content_start)
        if is_pre_content and words >= 3:
            normalized = normalize_text(text)
            reason = next((reason for value, reason in duplicates if value and value == normalized), None)
            if reason:
                remover.remove(el, reason)
                continue

        is_label = is_pre_content and not _SENTENCE_PUNCT.test(text)
        if (
            is_label
            and el.tag_name in ("DIV", "P")
            and words <= 10
            and (has_date or _RELATIVE_TIME.test(text))
            and not _METADATA_LABEL.test(text)
            and not any(count_words(b.text_content) > 8 for b in el.query_selector_all(f"p, {_HEADINGS}"))
        ):
            remover.remove(el, "article metadata header block")
            continue
        if is_label and el.tag_name == "DIV" and words <= 5 and _is_category_badge(el, text):
            remover.remove(el, "category badge")
            continue

        if (
            is_pre_content
            and not byline_found
            and words >= 2
            and _STARTS_WITH_BY.test(text)
            and not _SENTENCE_END.test(text)
        ):
            remover.remove(_walk_up_to_wrapper(el, text, main_content), "author byline")
            byline_found = True
            continue

        # With a date, a read time can go at any position. Without one, only above the content.
        if (
            _READ_TIME.test(text)
            and (not el.query_selector(_BLOCKS) if has_date else words <= 5 and is_pre_content)
            and not trim(_strip_all(text, _READ_TIME_STRIP))
        ):
            target = el if has_date else _walk_up_to_wrapper(el, text, main_content)
            remover.remove(target, "read time metadata")
            continue

        if not has_date or not is_pre_content:
            continue
        if (
            not author_date_found
            and 2 <= words <= 10
            and not _METADATA_LABEL.test(text)
            and _is_name_only(_strip_all(text, _BYLINE_STRIP))
        ):
            remover.remove(_walk_up_to_wrapper(el, text, main_content), "author date metadata")
            author_date_found = True
            continue
        if words <= 5 and not trim(_DATE_SEPARATORS.replace(_strip_all(text, _DATE_STRIP), "")):
            remover.remove(_walk_up_to_wrapper(el, text, main_content), "standalone date metadata")


def _remove_boundary_dates(main_content: Element, content: _ContentText, remover: _Remover) -> None:
    """Remove dates on their own near the start or end. A date in prose stays."""
    for time in main_content.query_selector_all("time"):
        if time.parent_node is None:
            continue
        target = time
        text = trimmed_text(time)
        while (parent := _wrapping_parent(target, main_content)) is not None and trimmed_text(parent) == text:
            tag = parent.tag_name.lower()
            if tag not in ("p", "i", "em", "span", "b", "strong", "small"):
                break
            target = parent
            if tag == "p":
                break
        if count_words(text) > 10:
            continue
        position = content.find(text)
        if position > 200 and content.distance_from_end(text, position) > 200:
            continue
        remover.remove(target, "boundary date element")


def _is_metadata_item(item: Element) -> bool:
    text = trimmed_text(item)
    return count_words(text) <= 8 and not _SENTENCE_END.test(text)


def _remove_metadata_lists(main_content: Element, content: _ContentText, remover: _Remover) -> None:
    """Remove lists of short label and value pairs near the start or end of the content."""
    for list_ in main_content.query_selector_all("ul, ol, dl"):
        if list_.parent_node is None or list_.closest("#footnotes"):
            continue
        # Lists in an item or a cell belong to that item or cell.
        parent = list_.parent_element
        if (parent is not None and parent.closest("li")) or list_.closest("td, th"):
            continue
        is_dl = list_.tag_name == "DL"
        items = [child for child in list_.children if child.tag_name == ("DD" if is_dl else "LI")]
        # A dl with one item can be an author block. A ul or ol with one item is content.
        if not (1 if is_dl else 2) <= len(items) <= 8:
            continue

        text = trimmed_text(list_)
        position = content.find(text)
        if position > 500 and content.distance_from_end(text, position) > 500:
            continue
        # A heading or a text that ends with ":" introduces a content list.
        previous = list_.previous_element_sibling
        if previous is not None and (_is_or_contains_heading(previous) or trimmed_text(previous).endswith(":")):
            continue
        if count_words(text) > 30 or not all(_is_metadata_item(item) for item in items):
            continue
        remover.remove(_walk_up_to_wrapper(list_, text, main_content), "blog metadata list")


def _is_link_to_parent_path(link: Element, page_url: URL) -> bool:
    url = _try_parse_url(link.get_attribute("href") or "", page_url)
    if url is None or _host(url) != _host(page_url):
        return False
    path, page_path = url.pathname, page_url.pathname
    if path in ("/", page_path):
        return False
    # Compare whole segments. /blog is a parent of /blog/post but not of /blogosphere/post.
    if page_path.startswith(path if path.endswith("/") else path + "/"):
        return True
    return _PARENT_INDEX.test(path.split("/")[-1]) and page_path.startswith(_LAST_SEGMENT.replace(path, "/"))


def _remove_section_breadcrumbs(main_content: Element, page_url: URL, remover: _Remover) -> None:
    """Remove short elements with a link to a parent path, and back links such as "← back"."""
    first_heading = main_content.query_selector("h1, h2, h3")
    for el in main_content.query_selector_all("div, span, p, a[href]"):
        if el.parent_node is None:
            continue
        text = trimmed_text(el)
        if count_words(text) > 10 or el.query_selector(_BLOCKS):
            continue
        is_link = el.matches("a[href]")
        if is_link:
            # A link in other text is a breadcrumb only above the first heading.
            parent = _wrapping_parent(el, main_content)
            if parent is not None and trimmed_text(parent) != text:
                if el.closest("p") or first_heading is None or not is_node_before(el, first_heading):
                    continue
        link = el if is_link else el.query_selector("a[href]")
        if link is not None and _is_link_to_parent_path(link, page_url):
            remover.remove(el, "section breadcrumb")


def _has_text_after(el: Element, main_content: Element) -> bool:
    current: Element | None = el
    while current is not None and current is not main_content:
        sibling = current.next_element_sibling
        while sibling is not None:
            if trimmed_text(sibling):
                return True
            sibling = sibling.next_element_sibling
        current = current.parent_element
    return False


def _is_external_link_item(item: Element, page_url: URL) -> bool:
    """True if a list item is mostly links to other sites."""
    links = item.query_selector_all("a[href]")
    if not links:
        return False
    for link in links:
        url = _try_parse_url(link.get_attribute("href") or "", page_url)
        if url is not None and _host(url) == _host(page_url):
            return False
    return _trimmed_length(links) >= len(utf16(trimmed_text(item))) * 0.6


def _remove_trailing_external_links(main_content: Element, page_url: URL, remover: _Remover) -> None:
    """Remove a heading and a list of links to other sites at the end, such as affiliate picks."""
    for heading in main_content.query_selector_all("h2, h3, h4, h5, h6"):
        list_ = heading.next_element_sibling
        if list_ is None or list_.tag_name not in ("UL", "OL"):
            continue
        items = [child for child in list_.children if child.tag_name == "LI"]
        if len(items) < 2 or _has_text_after(list_, main_content):
            continue
        if all(_is_external_link_item(item, page_url) for item in items):
            remover.record(heading, "trailing external link list")
            remover.remove(list_, "trailing external link list")
            heading.remove()


def _is_link_dense(paragraph: Element) -> bool:
    text = _SPACES.replace(trimmed_text(paragraph), " ")
    links = paragraph.query_selector_all("a[href]")
    if not links or _trimmed_length(links) / (len(utf16(text)) or 1) <= 0.6:
        return False
    for link in links:
        if link_text := trimmed_text(link):
            text = text.replace(link_text, "")
    return not _SENTENCE_PUNCT.test(text)


def _remove_trailing_related_posts(main_content: Element, remover: _Remover) -> None:
    """Remove a last container that holds only paragraphs of links."""
    block = main_content.last_element_child
    while block is not None and block.tag_name in ("HR", "BR"):
        block = block.previous_element_sibling
    if block is None or block.tag_name not in ("SECTION", "DIV", "ASIDE"):
        return
    children = [child for child in block.children if child.tag_name != "BR" and trimmed_text(child)]
    if len(children) >= 2 and all(child.tag_name == "P" and _is_link_dense(child) for child in children):
        remover.remove(block, "trailing related posts block")


def _remove_trailing_thin_sections(main_content: Element, remover: _Remover) -> None:
    """Remove the last children if they have a heading but little prose. They are often prompts."""
    total_words = count_words(main_content.text_content)
    if total_words <= 300:
        return
    trailing: list[Element] = []
    trailing_words = 0
    child = main_content.last_element_child
    while child is not None:
        if child.id != "footnotes":
            if child.tag_name == "HR":
                trailing.append(child)
                break
            # The text of an SVG is not prose.
            svg_words = sum(count_words(svg.text_content) for svg in child.query_selector_all("svg"))
            words = count_words(trimmed_text(child)) - svg_words
            if words > 25:
                break
            trailing_words += words
            trailing.append(child)
        child = child.previous_element_sibling

    if trailing_words >= total_words * 0.15 or not any(_is_or_contains_heading(el) for el in trailing):
        return
    if any(el.query_selector(CONTENT_ELEMENT_SELECTOR) for el in trailing):
        return
    # Two prose paragraphs or more make a real section, such as a conclusion.
    if sum(el.tag_name == "P" and count_words(el.text_content) > 5 for el in trailing) >= 2:
        return
    for el in trailing:
        remover.remove(el, "trailing thin section")


def _remove_boilerplate(main_content: Element, remover: _Remover) -> None:
    """Cut the content at end-of-article sentences, such as "Originally published in"."""
    content = _ContentText(main_content)
    for el in main_content.query_selector_all("p, div, span, section"):
        if el.parent_node is None or el.closest("pre, code"):
            continue
        text = trimmed_text(el)
        if not 1 <= count_words(text) <= 50:
            continue
        for pattern in _BOILERPLATE:
            if not pattern.test(text):
                continue
            target = el
            while (parent := _wrapping_parent(target, main_content)) is not None and not target.next_element_sibling:
                target = parent
            if content.find(target.text_content) >= 200:
                remover.remove_to_end(target, main_content)
                break
            # The target is a wrapper of the whole article. Remove only the sentence, if it is last.
            if target is not el and el.next_element_sibling is None:
                remover.remove(el, "boilerplate text")


def _remove_thin_preceding_section(target: Element, remover: _Remover) -> None:
    """Remove a promo block just before ``target``."""
    section = target.previous_element_sibling
    if section is None or count_words(section.text_content) >= 50 or section.query_selector(CONTENT_ELEMENT_SELECTOR):
        return
    # After a heading, it is the body of a named section.
    before = section.previous_element_sibling
    if before is None or not _is_or_contains_heading(before):
        remover.remove(section, "thin CTA section")


def _remove_related_sections(main_content: Element, content: _ContentText, remover: _Remover) -> None:
    """Remove sections with headings such as "Related posts" or "About the author"."""
    for heading in main_content.query_selector_all("h2, h3, h4, h5, h6"):
        if heading.parent_node is None:
            continue
        text = trimmed_text(heading)
        is_cta = _CTA_HEADING.test(text)
        if not is_cta and not _RELATED_HEADING.test(text):
            continue
        if content.find(text) < 500:
            continue

        target = _walk_up_isolated(heading, main_content)
        if _has_following_prose(target):
            # The rest of the article follows, so remove only this block.
            if target is not heading:
                remover.remove(target, "inline related content section")
            continue
        if target is heading:
            if not is_cta:
                continue
            remover.remove_with_following(heading)
        else:
            _remove_thin_preceding_section(target, remover)
            remover.record(target, "related content section")
            remover.remove_to_end(target, main_content)
        return


def _remove_related_intros(main_content: Element, remover: _Remover) -> None:
    """Remove "For more on ..." paragraphs. Selector removal took the embeds they introduced."""
    for el in main_content.query_selector_all("p"):
        text = trimmed_text(el)
        if _RELATED_INTRO.test(text) and count_words(text) <= 20 and not el.query_selector(CONTENT_ELEMENT_SELECTOR):
            remover.remove(el, "related content intro")


def _is_card(el: Element) -> bool:
    return bool(el.query_selector("img, picture") and el.query_selector("h2, h3, h4, a[href]"))


def _remove_related_cards(main_content: Element, content: _ContentText, remover: _Remover) -> None:
    """Remove grids of related posts that have no heading."""
    content_words = count_words(content.text)
    for el in main_content.query_selector_all("div, ul, ol"):
        cards = el.children
        # Two cards need two images. This check is cheaper than the one per child.
        if len(cards) < 2 or len(el.query_selector_all("img, picture")) < 2:
            continue
        card_count = sum(map(_is_card, cards))
        if card_count < 2 or card_count < len(cards) * 0.7:
            continue

        first_text = utf16(trimmed_text(cards[0]))[:30]
        if len(first_text) >= 5:
            if content.text.find(first_text) < 500:
                continue
        # Cards without titles must all be links. A gallery of images is not a list of related posts.
        elif (
            not all(card.query_selector("a[href]") for card in cards) or _preceding_prose_words(el, main_content) < 100
        ):
            continue

        grid_words = count_words(el.text_content)
        if content_words > 0 and grid_words / content_words > 0.3:
            continue
        target = _walk_up_isolated(el, main_content)
        # With much more text than the grid, the target is an article section with a row of images.
        if target is el or count_words(target.text_content) > grid_words * 2 + 15:
            continue
        if _has_following_prose(target):
            continue
        _remove_thin_preceding_section(target, remover)
        remover.record(target, "related post cards")
        remover.remove_with_following(target)
        return


def _remove_newsletter_signup(main_content: Element, remover: _Remover) -> None:
    for el in main_content.query_selector_all("div, section, aside"):
        if not el.closest("pre, code") and _is_newsletter_element(el, 60):
            max_words = count_words(trimmed_text(el)) * 2 + 15
            remover.remove(_walk_up_to_word_limit(el, main_content, max_words), "newsletter signup")
            break
    for el in main_content.query_selector_all("ul"):
        if _is_newsletter_element(el, 30):
            remover.remove(el, "newsletter signup list")
            break


def _remove_author_contact(main_content: Element, content: _ContentText, remover: _Remover) -> None:
    """Remove a block near the end with a label such as "Written by" and an email or phone number."""
    for el in main_content.query_selector_all("div, section"):
        text = trimmed_text(el)
        if not 2 <= count_words(text) <= 40:
            continue
        position = content.text.find(utf16(text)[:60])
        if position < 0 or content.distance_from_end(text, position) > 300:
            continue
        labels = el.query_selector_all("div, span, p, dt, dd, li")
        if not any(_AUTHOR_CONTACT_LABEL.test(trimmed_text(label)) for label in labels):
            continue
        if _EMAIL.test(text) or _PHONE.test(text) or el.query_selector('a[href^="mailto:"]'):
            remover.remove(_walk_up_isolated(el, main_content), "author contact block")
            return


def _remove_share_widgets(main_content: Element, remover: _Remover) -> None:
    """Remove short containers with a label such as "Share" or "Written by"."""
    for el in main_content.query_selector_all("p, span, div"):
        if el.parent_node is None or not _SHARE_AUTHOR_LABEL.test(trimmed_text(el)):
            continue
        if el.closest("pre, code") or el.query_selector("pre, code"):
            continue
        container = _walk_up_to_word_limit(el, main_content, 15)
        if not container.query_selector(_CONTENT_ELEMENT_NO_IMG_SELECTOR):
            remover.remove(container, "author/share widget")


def _remove_social_counters(main_content: Element, content: _ContentText, remover: _Remover) -> None:
    """Remove counters such as "9 Likes" near the end, or anywhere in a link without href."""
    for el in main_content.query_selector_all("a, p, div, span"):
        if el.parent_node is None:
            continue
        text = trimmed_text(el)
        if not _SOCIAL_COUNTER.test(text) or el.closest("pre, code") or el.query_selector("pre, code"):
            continue
        if el.tag_name == "A":
            if el.get_attribute("href"):
                continue
        elif content.distance_from_end(text, content.find(text)) > 200:
            continue
        remover.remove(_walk_up_to_wrapper(el, text, main_content), "social engagement counter")


def _remove_trailing_tag_links(main_content: Element, content: _ContentText, remover: _Remover) -> None:
    for el in main_content.query_selector_all("div"):
        if el.parent_node is None:
            continue
        text = trimmed_text(el)
        if not 1 <= count_words(text) <= 10 or _SENTENCE_PUNCT.test(text):
            continue
        if el.query_selector(CONTENT_ELEMENT_SELECTOR):
            continue
        position = content.find(text)
        if position < 0 or content.distance_from_end(text, position) > 300:
            continue
        links = el.query_selector_all("a[href]")
        if links and _trimmed_length(links) / len(utf16(text)) >= 0.8:
            remover.remove(el, "trailing tag link block")


def remove_by_content_pattern(
    main_content: Element,
    debug: bool,
    url: str,
    title: str,
    description: str,
    debug_removals: list[DebugRemoval] | None = None,
) -> None:
    remover = _Remover(debug_removals if debug else None)
    # The start of the prose. Steps for metadata above the content compare positions with it.
    content_start = find_content_start(main_content, title)

    _remove_breadcrumb_list(main_content, remover)
    _remove_banner_links(main_content, remover)
    _remove_hero_header(main_content, content_start, remover)
    _remove_audio_players(main_content, content_start, remover)

    # Later steps use the text from before their own removals.
    content = _ContentText(main_content)
    page_url = _try_parse_url(url)

    _remove_table_of_contents(main_content, content, page_url, remover)
    _remove_short_metadata(main_content, content, content_start, title, description, remover)
    _remove_boundary_dates(main_content, content, remover)
    _remove_metadata_lists(main_content, content, remover)
    if page_url is not None and page_url.pathname:
        _remove_section_breadcrumbs(main_content, page_url, remover)
    if page_url is not None and _host(page_url):
        _remove_trailing_external_links(main_content, page_url, remover)
    _remove_trailing_related_posts(main_content, remover)
    _remove_trailing_thin_sections(main_content, remover)
    _remove_boilerplate(main_content, remover)
    _remove_related_sections(main_content, content, remover)
    _remove_related_intros(main_content, remover)
    _remove_related_cards(main_content, content, remover)
    _remove_newsletter_signup(main_content, remover)
    _remove_author_contact(main_content, content, remover)
    _remove_share_widgets(main_content, remover)
    _remove_social_counters(main_content, content, remover)
    _remove_trailing_tag_links(main_content, content, remover)
