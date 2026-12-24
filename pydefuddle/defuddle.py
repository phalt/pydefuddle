"""The extraction pipeline. Port of upstream ``src/defuddle.ts``.

Upstream also reads media queries and computed styles, but only in a browser. See ``docs/parity.md``.
"""

from __future__ import annotations

import json
import logging
import math
import re
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from typing import Any, TypeVar

from pydefuddle._js import js_re, parse_float, parse_int, trim, truthy
from pydefuddle._url import InvalidURL, parse_url
from pydefuddle.constants import BLOCK_ELEMENTS_SELECTOR, ENTRY_POINT_ELEMENTS, HIDDEN_EXACT_SKIP_SELECTOR
from pydefuddle.dom import Comment, Document, Element, Node, SelectorError, Text, parse_document
from pydefuddle.elements.callouts import standardize_callouts
from pydefuddle.elements.footnotes import FOOTNOTE_SECTION_RE, standardize_footnotes
from pydefuddle.elements.images import extract_largest_url_from_srcset
from pydefuddle.extractors import BaseExtractor, ExtractorOptions, ExtractorResult, extractor_type, find_extractor
from pydefuddle.markdown import html_to_markdown
from pydefuddle.metadata import DefuddleMetadata, extract_metadata
from pydefuddle.removals.content_patterns import remove_by_content_pattern, remove_eyebrow_label
from pydefuddle.removals.hidden import remove_hidden_elements
from pydefuddle.removals.metadata_block import remove_metadata_block
from pydefuddle.removals.scoring import find_best_element, score_and_remove, score_element
from pydefuddle.removals.selectors import remove_by_selector
from pydefuddle.removals.small_images import find_small_images, remove_small_images
from pydefuddle.standardize import standardize_content, standardize_extractor_output
from pydefuddle.types import DebugRemoval, DefuddleOptions, DefuddleResult, MetaTagItem
from pydefuddle.utils import count_words
from pydefuddle.utils.dom import class_or_id_selector, decode_html_entities, parse_html, strip_unsafe_elements

logger = logging.getLogger("pydefuddle")

_T = TypeVar("_T")


@dataclass
class _Extraction:
    content: str
    word_count: int
    metadata: DefuddleMetadata
    removals: list[DebugRemoval] = field(default_factory=list)
    content_selector: str = ""
    profile: dict[str, float] | None = None
    extractor_type: str = ""
    variables: dict[str, str] = field(default_factory=dict)


# Text


_TAG = js_re(r"/<[^>]*>/g")
_NUMERIC_ENTITY = js_re(r"/&#\d+;/g")
_NAMED_ENTITY = js_re(r"/&\w+;/g")
_COMMON_ENTITIES = [
    (js_re(f"/&{name};/gi"), char)
    for name, char in (("nbsp", " "), ("amp", "&"), ("lt", "<"), ("gt", ">"), ("quot", '"'))
]


def _count_html_words(content: str) -> int:
    text = _TAG.replace(content, " ")
    for pattern, char in _COMMON_ENTITIES:
        text = pattern.replace(text, char)
    return count_words(_NAMED_ENTITY.replace(_NUMERIC_ENTITY.replace(text, " "), " "))


# schema.org data

_JSON_COMMENT = js_re(r"/\/\*[\s\S]*?\*\/|^\s*\/\/.*$/gm")
_JSON_CDATA = js_re(r"/^\s*<!\[CDATA\[([\s\S]*?)\]\]>\s*$/")
_JSON_COMMENT_EDGE = js_re(r"/^\s*(\*\/|\/\*)\s*|\s*(\*\/|\/\*)\s*$/g")


def _reject_constant(name: str) -> None:
    raise ValueError(f"{name} is not JSON")


def _decode_strings(item: Any) -> Any:
    if isinstance(item, str):
        return decode_html_entities(item)
    if isinstance(item, list):
        return [_decode_strings(i) for i in item]
    if isinstance(item, dict):
        return {key: _decode_strings(value) for key, value in item.items()}
    return item


def _extract_schema_org_data(doc: Document) -> list[Any]:
    items: list[Any] = []
    for script in doc.query_selector_all('script[type="application/ld+json"]'):
        source = _JSON_COMMENT.replace(script.text_content, "")
        source = _JSON_CDATA.replace(source, "$1")
        source = trim(_JSON_COMMENT_EDGE.replace(source, ""))
        try:
            data = json.loads(source, parse_constant=_reject_constant)
        except (ValueError, RecursionError) as error:
            logger.debug("Invalid schema.org data: %s", error)
            continue
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items.extend(data["@graph"])
        elif data is not None:
            items.append(data)
    return [_decode_strings(item) for item in items]


def _schema_text(data: Any, depth: int = 0) -> str:
    """The first ``text`` or ``articleBody`` in schema.org data."""
    if not data or depth > 10:
        return ""
    for item in data if isinstance(data, list) else [data]:
        if isinstance(item, list):
            if found := _schema_text(item, depth + 1):
                return found
        elif isinstance(item, dict):
            for key in ("text", "articleBody"):
                if isinstance(item.get(key), str) and item[key]:
                    return item[key]
            if isinstance(item.get("@graph"), list) and (found := _schema_text(item["@graph"], depth + 1)):
                return found
    return ""


_PARAGRAPH_BREAK = js_re(r"/\n\s*\n/")


def _find_element_by_schema_text(root: Element, schema_text: str) -> Element | None:
    """The smallest element that holds the start of the text and 80% of its word count."""
    phrase = trim(trim(_PARAGRAPH_BREAK.split(schema_text)[0])[:100])
    if not phrase:
        return None
    minimum = count_words(schema_text) * 0.8
    best: Element | None = None
    best_size = math.inf
    for el in root.query_selector_all("*"):
        text = el.text_content
        if phrase in text:
            words = count_words(text)
            if minimum <= words < best_size:
                best_size = words
                best = el
    return best


# Images

_IMAGE_SIZE_WORD = js_re(
    r"/^(?:large|medium|small|thumb|thumbnail|full|original|scaled|\d+x\d+|\d+x|[wh]\d+|\d+[wh])$/"
)
_FILE_EXTENSION = js_re(r"/\.[a-z0-9]+$/")
_NAME_SEPARATOR = js_re(r"/[-_.@]+/")
_PROTOCOL = js_re(r"/^https?:\/\//")
_LEADING_COMMA = js_re(r"/^,\s*/")
_URL_WIDTH = js_re(r"/(?:width[=:/]|[/,?&]w[_:=])(\d+)/")
_SRCSET_WIDTH_ENTRY = js_re(r"/(.+?)\s+(\d+(?:\.\d+)?)w/g")
_SRCSET_ENTRY = js_re(r"/(.+?)\s+(\d+(?:\.\d+)?[wx])/g")
_CDN_WIDTH = js_re(r"/,w_\d+/g")
_CDN_CROP = js_re(r"/,c_\w+/g")


def _attr(el: Element, name: str) -> str:
    return el.get_attribute(name) or ""


def _image_stem(src: str) -> str:
    """The file name without its extension and size words: ``portrait-large.webp`` is ``portrait``."""
    path = src
    try:
        url = parse_url(src, "https://example.invalid")
        # Image proxies such as Next.js /_next/image name the file in ?url=
        proxied = url.search_param("url")
        path = parse_url(proxied, url).pathname if proxied else url.pathname
    except InvalidURL:
        pass
    name = _FILE_EXTENSION.replace(path.split("/")[-1].lower(), "")
    return "-".join(w for w in _NAME_SEPARATOR.split(name) if w and not _IMAGE_SIZE_WORD.test(w))


def _normalize_src(url: str) -> str:
    return _PROTOCOL.replace(url, "").split("?")[0]


def _url_width(img: Element) -> int:
    m = _URL_WIDTH.match(_attr(img, "src"))
    return int(m[1]) if m else 0


def _pick_best_image(a: Element, b: Element) -> Element:
    def tier(img: Element) -> int:
        return 2 if img.get_attribute("srcset") else 1 if img.closest("picture") else 0

    return b if (tier(b), _url_width(b)) > (tier(a), _url_width(a)) else a


def _keep_best_image(group: list[Element]) -> None:
    best = group[0]
    for candidate in group[1:]:
        winner = _pick_best_image(best, candidate)
        loser = candidate if winner is best else best
        # Keep the alt text and fallback src a copy had and the winner lacks.
        for name in ("alt", "src"):
            value = trim(_attr(loser, name))
            if value and not trim(_attr(winner, name)):
                winner.set_attribute(name, value)
        loser.remove()
        best = winner


def _no_visible_content_between(a: Node, b: Node) -> bool:
    """True if only whitespace and wrapper markup sit between ``a`` and the later node ``b``."""

    def following(node: Node) -> Node | None:
        if node.first_child is not None:
            return node.first_child
        current: Node | None = node
        while current is not None:
            if current.next_sibling is not None:
                return current.next_sibling
            current = current.parent_node
        return None

    node = following(a)
    while node is not None and node is not b:
        if isinstance(node, Text) and trim(node.data):
            return False
        node = following(node)
    return True


def _deduplicate_figure_images(figure: Element) -> None:
    images = [i for i in figure.query_selector_all("img") if not i.closest("noscript")]
    if len(images) < 2:
        return
    # A copy has the same file name apart from size words, and the same alt or none, so a
    # gallery's different images stay apart.
    groups: dict[str, list[Element]] = {}
    unlabeled: dict[str, list[Element]] = {}
    for img in images:
        src = _attr(img, "src") or extract_largest_url_from_srcset(_attr(img, "srcset")) or ""
        if not src or src.startswith("data:"):
            continue
        alt = trim(_attr(img, "alt"))
        stem = _image_stem(src)
        if alt:
            groups.setdefault(f"{alt}\n{stem}", []).append(img)
        else:
            unlabeled.setdefault(stem, []).append(img)
    for stem, imgs in unlabeled.items():
        labeled = next((key for key in groups if key.endswith(f"\n{stem}")), None)
        if labeled is not None:
            groups[labeled].extend(imgs)
        else:
            groups[stem] = imgs

    for group in groups.values():
        if len(group) < 2:
            continue
        # Images with alt text and the same src are deliberate repeats.
        src = group[0].get_attribute("src")
        if trim(_attr(group[0], "alt")) and all(img.get_attribute("src") == src for img in group):
            continue
        _keep_best_image(group)


def _deduplicate_images(body: Element) -> None:
    for figure in body.query_selector_all("figure"):
        _deduplicate_figure_images(figure)

    # Lazy loading can render an image twice, a placeholder next to the real one. Images that
    # text separates are real content, even when they share their alt text.
    images = body.query_selector_all("img")
    for img, other in zip(images, images[1:]):
        if img.parent_element is None or other.parent_element is None:
            continue
        if img.closest("noscript, figure") or other.closest("noscript, figure"):
            continue
        alt, src, other_src = trim(_attr(img, "alt")), _attr(img, "src"), _attr(other, "src")
        if not alt or trim(_attr(other, "alt")) != alt:
            continue
        if not src or not other_src or src == other_src or src.startswith("data:") or other_src.startswith("data:"):
            continue
        if _no_visible_content_between(img, other):
            _keep_best_image([img, other])

    # Lightbox copies: <a href="full.jpg"><img src="thumb.jpg"></a><img src="full.jpg">
    for img in body.query_selector_all("img"):
        src = _attr(img, "src")
        if img.parent_element is None or img.closest("a, figure, noscript") or not src or src.startswith("data:"):
            continue
        links = [c for c in img.parent_element.children if c.node_name == "A" and c.has_attribute("href")]
        if any(a.query_selector("img") and _normalize_src(_attr(a, "href")) == _normalize_src(src) for a in links):
            img.remove()


def _largest_image_src(img: Element) -> str:
    srcset = _attr(img, "srcset")
    if not srcset:
        return _attr(img, "src")
    best_url = ""
    best_width = 0.0
    for m in _SRCSET_WIDTH_ENTRY.finditer(srcset):
        url = trim(m[1])
        if m.start() > 0:
            url = _LEADING_COMMA.replace(url, "")
        width = parse_float(m[2]) or 0.0
        if url and width > best_width:
            best_width = width
            best_url = url
    url = best_url or _attr(img, "src")
    # Remove CDN size limits (Cloudinary style: ",w_852,c_limit") to get the full resolution.
    return _CDN_CROP.replace(_CDN_WIDTH.replace(url, ""), "")


def _remove_cover_image(body: Element, metadata_image: str) -> str | None:
    """Remove the page's cover image from the content. Returns its highest-resolution URL."""
    if not metadata_image:
        return None
    normalized = _normalize_src(metadata_image)
    for img in body.query_selector_all("img"):
        src = _attr(img, "src")
        if not src or src.startswith("data:") or _normalize_src(src) != normalized:
            continue
        best_url = _largest_image_src(img)
        # A caption marks deliberate use in the content.
        figure = img.closest("figure")
        if figure is None or figure.query_selector("figcaption") is None:
            img.remove()
        return best_url
    return None


def _is_lazy_image_context(noscript: Element) -> bool:
    """True inside a lazy-loading image wrapper, as opposed to a standalone tracking pixel."""
    if noscript.closest("figure"):
        return True
    parent = noscript.parent_element
    if parent is None:
        return False
    if any("lazy" in s.class_name.lower() for s in parent.children if s is not noscript):
        return True
    class_name = parent.class_name.lower()
    return any(word in class_name for word in ("image", "img", "picture", "photo", "media"))


def _move_srcset_to_end(body: Element) -> None:
    """Upstream renames React's ``srcSet`` attribute, which also matches ``srcset`` and changes the order."""
    for el in body.query_selector_all("img, source"):
        srcset = el.get_attribute("srcset")
        if srcset is not None:
            el.remove_attribute("srcset")
            el.set_attribute("srcset", srcset)


def _resolve_noscript_images(body: Element) -> None:
    """Replace placeholder images with the real ones that pages put in ``<noscript>``."""
    for noscript in body.query_selector_all("noscript"):
        real = noscript.query_selector("img")
        if real is None:
            html = noscript.inner_html
            if "<img" not in html:
                html = noscript.text_content
            if "<img" not in html:
                continue
            real = parse_html(body.owner_document, html).query_selector("img")
        parent = noscript.parent_element
        if real is None or parent is None:
            continue
        real_src = _attr(real, "src")
        if not real_src or real_src.startswith("data:"):
            continue

        alt = real.get_attribute("alt")
        placeholder = next(
            (
                img
                for img in parent.children
                if img.node_name == "IMG"
                and _attr(img, "src").startswith("data:")
                and alt
                and img.get_attribute("alt") == alt
            ),
            None,
        )
        if placeholder is not None:
            placeholder.set_attribute("src", real_src)
            if srcset := _attr(real, "srcset"):
                placeholder.set_attribute("srcset", srcset)
        elif _is_lazy_image_context(noscript):
            container = noscript.closest("figure") or parent
            has_real_image = any(
                not img.closest("noscript") and _attr(img, "src") and not _attr(img, "src").startswith("data:")
                for img in container.query_selector_all("img")
            )
            if not has_real_image:
                parent.insert_before(real.clone_node(True), noscript)


# Document preparation


def _flatten_declarative_shadow_roots(doc: Document) -> None:
    """Move the content of server-rendered shadow roots into the page."""
    # Moving content can expose nested templates, so bound the depth.
    for _ in range(10):
        templates = []
        for template in doc.query_selector_all("body template[shadowrootmode], body template[shadowroot]"):
            mode = template.get_attribute("shadowrootmode")
            if mode is None:
                mode = _attr(template, "shadowroot")
            if mode.lower() in ("open", "closed"):
                templates.append(template)
        if not templates:
            return
        for template in templates:
            source = template.content if template.content is not None and template.content.first_child else template
            template.before(*source.child_nodes)
            template.remove()


_REACT_SWAP = js_re(r"/\$RC\(\"(B:\d+)\",\"(S:\d+)\"\)/g")


def _resolve_streamed_content(doc: Document) -> None:
    """Do the swaps that React's streaming SSR scripts do in a browser."""
    swaps = [
        (m[1], m[2])
        for script in doc.query_selector_all("script")
        if "$RC(" in script.text_content
        for m in _REACT_SWAP.finditer(script.text_content)
    ]
    for template_id, content_id in swaps:
        template = doc.get_element_by_id(template_id)
        content = doc.get_element_by_id(content_id)
        if template is None or content is None or template.parent_node is None:
            continue
        # Remove the fallback after the template, up to the <!--/$--> marker.
        found_marker = False
        while (node := template.next_sibling) is not None:
            node.remove()
            if isinstance(node, Comment) and node.data == "/$":
                found_marker = True
                break
        if not found_marker:
            continue
        template.before(*content.child_nodes)
        template.remove()
        content.remove()


# Content selection


def _find_main_content(doc: Document) -> Element | None:
    count = len(ENTRY_POINT_ELEMENTS)
    candidates = [
        (el, (count - index) * 40 + score_element(el), index)
        for index, selector in enumerate(ENTRY_POINT_ELEMENTS)
        for el in doc.query_selector_all(selector)
    ]
    if not candidates:
        return _find_content_by_scoring(doc)
    candidates.sort(key=lambda c: -c[1])
    top = candidates[0]

    if len(candidates) == 1 and top[0].node_name == "BODY":
        if table_content := _find_table_based_content(doc):
            return table_content

    # Prefer a contained candidate that matched a more specific selector, so that <main> does
    # not win over its <article> because of the noise around it. A child needs more than 50
    # words. Several children with the same selector mean a listing page, where the parent is
    # the content.
    best = top
    for child in candidates[1:]:
        if child[2] < best[2] and best[0].contains(child[0]) and count_words(child[0].text_content) > 50:
            if sum(c[2] == child[2] and top[0].contains(c[0]) for c in candidates) <= 1:
                best = child
    return best[0]


def _is_layout_table(table: Element) -> bool:
    if (parse_int(_attr(table, "width")) or 0) > 400 or table.get_attribute("align") == "center":
        return True
    class_name = table.class_name.lower()
    if "content" in class_name or "article" in class_name:
        return True
    style_width = re.search(r"(?:^|;)\s*width\s*:\s*(\d+)[^;]*px", _attr(table, "style"), re.I)
    if style_width and int(style_width[1]) > 400:
        return True
    # A row with two or more cells, where at least one has an explicit width.
    for row in table.get_elements_by_tag_name("tr"):
        cells = [c for c in row.children if c.node_name == "TD"]
        if len(cells) >= 2 and any(c.get_attribute("width") for c in cells):
            return True
    return False


def _find_table_based_content(doc: Document) -> Element | None:
    if not any(map(_is_layout_table, doc.get_elements_by_tag_name("table"))):
        return None
    best_cell = find_best_element(doc.get_elements_by_tag_name("td"))
    root = doc.body or doc.document_element
    if best_cell is None or root is None:
        return None
    # More text outside the best cell than inside it means the tables are peripheral.
    if count_words(best_cell.text_content) * 2 < count_words(root.text_content):
        return None
    return best_cell


def _find_content_by_scoring(doc: Document) -> Element | None:
    scored = [(score_element(el), el) for el in doc.query_selector_all(BLOCK_ELEMENTS_SELECTOR)]
    best = max(scored, key=lambda s: s[0], default=None)
    return best[1] if best and best[0] > 0 else None


_FOOTNOTE = js_re(r"/footnote/i")


def _adopt_external_footnotes(main_content: Element, body: Element | None) -> None:
    """Move footnote sections that live outside the main content into it."""
    if body is None or main_content is body:
        return
    for el in body.query_selector_all("div, section, aside"):
        if not _FOOTNOTE.test(el.class_name) and not _FOOTNOTE.test(el.id):
            continue
        if main_content.contains(el) or el.contains(main_content):
            continue
        heading = el.query_selector("h1, h2, h3, h4, h5, h6")
        if heading is not None and FOOTNOTE_SECTION_RE.test(trim(heading.text_content)):
            main_content.append_child(el)


def _element_selector(element: Element) -> str:
    """A selector that finds ``element`` again in a fresh clone of the document."""
    parts: list[str] = []
    current: Element | None = element
    while current is not None and current.parent_element is not None:
        selector = current.local_name.lower()
        id_selector = class_or_id_selector("id", current.id) if current.id else None
        if id_selector:
            selector += id_selector
        else:
            names = [n for n in re.split(r"[\t\n\f\r ]+", current.class_name) if class_or_id_selector("class", n)]
            selector += "".join(class_or_id_selector("class", n) or "" for n in names)
            same_tag = [c for c in current.parent_element.children if c.node_name == current.node_name]
            if sum(all(n in sibling.class_list for n in names) for sibling in same_tag) > 1:
                selector += f":nth-of-type({same_tag.index(current) + 1})"
        parts.append(selector)
        current = current.parent_element
    return " > ".join(reversed(parts))


# URLs

_QUOTE_START = js_re(r"/^\\?[\"']+/")
_QUOTE_END = js_re(r"/\\?[\"']+$/")
_SPACES = js_re(r"/\s+/")


def _resolve_relative_urls(element: Element, base_url: str) -> None:
    def resolve(url: str) -> str:
        # Some server templates ship escaped quoted hrefs such as \"mailto:...\".
        normalized = _QUOTE_END.replace(_QUOTE_START.replace(trim(url), ""), "")
        # A fragment points into the same document.
        if normalized.startswith("#"):
            return normalized
        try:
            return parse_url(normalized, base_url).href
        except InvalidURL:
            return normalized or url

    def resolve_srcset(srcset: str) -> str:
        # Split on descriptors and not on commas, because CDN URLs can contain commas.
        entries = []
        for m in _SRCSET_ENTRY.finditer(srcset):
            url = trim(m[1])
            entries.append(f"{resolve(_LEADING_COMMA.replace(url, '') if m.start() > 0 else url)} {m[2]}")
        if not entries:
            for entry in srcset.split(","):
                url, *rest = _SPACES.split(trim(entry))
                entries.append(" ".join([resolve(url) if url else url, *rest]))
        return ", ".join(entries)

    for name, transform in (("href", resolve), ("src", resolve), ("srcset", resolve_srcset), ("poster", resolve)):
        for el in element.query_selector_all(f"[{name}]"):
            if value := el.get_attribute(name):
                el.set_attribute(name, transform(value))


def _remove_all(elements: Iterable[Element]) -> None:
    for el in elements:
        el.remove()


_METADATA_VARIABLES = frozenset(["title", "author", "published", "site", "description", "image", "language"])


def _custom_variables(variables: dict[str, str]) -> dict[str, str]:
    return {key: value for key, value in variables.items() if key not in _METADATA_VARIABLES}


def _with_variables(metadata: DefuddleMetadata, variables: dict[str, str]) -> DefuddleMetadata:
    """Prefer the values of the site extractor. Upstream ignores its ``image``."""
    names = _METADATA_VARIABLES - {"image"}
    return replace(metadata, **{name: variables[name] for name in names if truthy(variables.get(name))})


class Defuddle:
    """Extracts the main content and the metadata of one HTML page."""

    def __init__(self, html: str | Document, url: str = "", options: DefuddleOptions | None = None):
        self.options = options or DefuddleOptions()
        # Upstream's default for a page without a URL.
        self._url = url or "about:blank"
        self._doc = parse_document(html, self._url) if isinstance(html, str) else html
        self._errors: list[str] = []
        self._pipeline_extractor: BaseExtractor | None = None
        self._small_images: set[str] | None = None
        self._schema_org_data = _extract_schema_org_data(self._doc)
        self._meta_tags = [
            MetaTagItem(m.get_attribute("name"), m.get_attribute("property"), decode_html_entities(c))
            for m in self._doc.query_selector_all("meta")
            if (c := m.get_attribute("content"))
        ]
        self._metadata = DefuddleMetadata()
        self._metadata = self._recover(self._extract_metadata) or self._metadata

    def parse(self) -> DefuddleResult:
        """Extract the page without network requests."""
        start = time.perf_counter()
        return self._result(self._recover(self._extract_with_retries) or self._fallback(), start)

    async def parse_async(self) -> DefuddleResult:
        """Extract the page. Some site extractors make requests, for example for transcripts and comments."""
        start = time.perf_counter()
        if self.options.use_async:
            extraction = await self._extract_async(lambda e: e.can_extract_async() and e.prefers_async())
            if extraction and trim(extraction.content):
                return self._result(extraction, start)
        extraction = self._recover(self._extract_with_retries)
        if self.options.use_async and not (extraction and extraction.word_count):
            fetched = await self._extract_async(lambda e: e.can_extract_async())
            # Images and embeds can be valid content with no words.
            if fetched and trim(fetched.content):
                extraction = fetched
        return self._result(extraction or self._fallback(), start)

    async def fetch_async_variables(self) -> dict[str, str]:
        """Only the extra variables of the site extractor, such as a transcript."""
        if not self.options.use_async:
            return {}
        extractor = self._find_extractor(lambda e: e.can_extract_async() and e.prefers_async())
        if extractor is None:
            return {}
        try:
            return _custom_variables((await extractor.extract_async()).variables)
        except Exception as error:
            self._record_error(error)
            return {}

    def _record_error(self, error: Exception) -> None:
        logger.warning("Error while processing %s", self._url, exc_info=error)
        message = f"{type(error).__name__}: {error}"
        if message not in self._errors:
            self._errors.append(message)

    def _recover(self, step: Callable[[], _T]) -> _T | None:
        """One page can always hold markup that breaks a step, so record the error and go on."""
        try:
            return step()
        except Exception as error:
            self._record_error(error)
            return None

    def _extract_metadata(self) -> DefuddleMetadata:
        return extract_metadata(self._doc, self._schema_org_data, self._meta_tags, self._url)

    def _fallback(self) -> _Extraction:
        content = self._fallback_body()
        return _Extraction(content, _count_html_words(content), self._metadata)

    def _result(self, extraction: _Extraction, start: float) -> DefuddleResult:
        metadata = extraction.metadata
        return DefuddleResult(
            content=extraction.content,
            markdown=html_to_markdown(extraction.content) if self.options.markdown else "",
            title=metadata.title,
            author=metadata.author,
            published=metadata.published,
            description=metadata.description,
            image=metadata.image,
            favicon=metadata.favicon,
            domain=metadata.domain,
            language=metadata.language,
            site_title=metadata.site,
            word_count=extraction.word_count,
            parse_time=round((time.perf_counter() - start) * 1000, 2),
            extractor_type=extraction.extractor_type,
            variables=extraction.variables,
            schema_org_data=self._schema_org_data,
            meta_tags=self._meta_tags,
            errors=self._errors,
            content_selector=extraction.content_selector,
            debug=extraction.removals if self.options.debug else None,
            profile=extraction.profile,
        )

    def _find_extractor(self, accepts: Callable[[BaseExtractor], bool]) -> BaseExtractor | None:
        options = ExtractorOptions(self.options.include_replies, self.options.language, self.options.fetch)
        return find_extractor(self._doc, self._url, self._schema_org_data, options, accepts)

    async def _extract_async(self, accepts: Callable[[BaseExtractor], bool]) -> _Extraction | None:
        extractor = self._find_extractor(accepts)
        if extractor is None:
            return None
        try:
            return self._from_extractor(await extractor.extract_async(), extractor)
        except Exception as error:
            self._record_error(error)
            return None

    def _from_extractor(self, extracted: ExtractorResult, extractor: BaseExtractor) -> _Extraction:
        content = self._sanitize_html(extracted.content_html)
        return _Extraction(
            content,
            _count_html_words(content),
            _with_variables(self._metadata, extracted.variables),
            extractor_type=extractor_type(extractor),
            variables=_custom_variables(extracted.variables),
        )

    def _extract_with_extractor(self, extractor: BaseExtractor) -> _Extraction | None:
        extracted = extractor.extract()
        if not extracted.content_selector:
            return self._from_extractor(extracted, extractor)
        self._pipeline_extractor = extractor
        try:
            result = self._extract(
                content_selector=extracted.content_selector, remove_low_scoring=False, remove_hidden_elements=False
            )
        finally:
            self._pipeline_extractor = None
        if result is None:
            return None
        return replace(
            result,
            metadata=_with_variables(result.metadata, extracted.variables),
            extractor_type=extractor_type(extractor),
            variables=_custom_variables(extracted.variables),
        )

    def _extract_with_retries(self) -> _Extraction | None:
        result = self._extract()
        # The retry options don't change what a site extractor returns.
        from_extractor = result is not None and bool(result.extractor_type)

        def words() -> int:
            return result.word_count if result else 0

        if not from_extractor and words() < 200:
            retry = self._extract(remove_partial_selectors=False)
            # A small gain means that the partial selectors removed clutter from a short article.
            # A large gain means that they removed the article.
            if retry and (result is None or retry.word_count > result.word_count * 2):
                result = retry

        # The page may reveal its content at runtime from a hidden wrapper.
        if not from_extractor and words() < 50:
            retry = self._extract(remove_hidden_elements=False)
            if retry and (result is None or retry.word_count > result.word_count * 2):
                result = retry
            if selector := self._recover(self._largest_hidden_content_selector):
                retry = self._extract(
                    remove_hidden_elements=False, remove_partial_selectors=False, content_selector=selector
                )
                if retry and (
                    result is None
                    or retry.word_count > result.word_count
                    or (
                        retry.word_count > max(20, result.word_count * 0.7) and len(retry.content) < len(result.content)
                    )
                ):
                    result = retry

        # The page may be an index, whose cards look like clutter.
        if not from_extractor and words() < 50:
            retry = self._extract(
                remove_low_scoring=False, remove_partial_selectors=False, remove_content_patterns=False
            )
            if retry and (result is None or retry.word_count > result.word_count):
                result = retry

        # Much longer text in schema.org data means that the wrong element was selected.
        schema_text = _schema_text(self._schema_org_data)
        if schema_text and _count_html_words(schema_text) > words() * 1.5:
            try:
                result = self._extract_schema_content(schema_text, result)
            except Exception as error:
                self._record_error(error)
        return result

    def _extract_schema_content(self, schema_text: str, result: _Extraction | None) -> _Extraction | None:
        original = self._doc
        self._doc = original.clone_node(True)
        try:
            body = self._doc.body
            if body is None:
                return result
            strip_unsafe_elements(body)
            _resolve_noscript_images(body)
            match = _find_element_by_schema_text(body, schema_text)
            if match is not None:
                retry = self._extract(content_selector=_element_selector(match))
                return retry if retry and (result is None or retry.word_count > result.word_count) else result
            content = self._sanitize_html(schema_text)
            word_count = _count_html_words(content)
            if result is None:
                return _Extraction(content, word_count, self._metadata)
            return replace(result, content=content, word_count=word_count)
        finally:
            self._doc = original

    def _extract(self, **overrides: Any) -> _Extraction | None:
        try:
            if self._pipeline_extractor is None:
                extractor = self._find_extractor(lambda e: e.can_extract())
                if extractor is not None:
                    return self._extract_with_extractor(extractor)
            return self._run_pipeline(replace(self.options, **overrides))
        except Exception as error:
            self._record_error(error)
            return None

    def _run_pipeline(self, options: DefuddleOptions) -> _Extraction | None:
        metadata = replace(self._metadata)
        removals: list[DebugRemoval] = []
        debug = options.debug
        times: dict[str, float] = {}

        @contextmanager
        def step(name: str) -> Iterator[None]:
            start = time.perf_counter()
            yield
            times[name] = round((time.perf_counter() - start) * 1000, 2)

        if self._small_images is None:
            self._small_images = find_small_images(self._doc, debug)
        with step("cloneDocument"):
            doc = self._doc.clone_node(True)
            if doc.body is not None:
                doc.body.normalize()
        with step("flattenShadowRoots"):
            if doc.body is not None:
                _flatten_declarative_shadow_roots(doc)
        if self._pipeline_extractor is not None:
            self._pipeline_extractor.prepare_document(doc)
        with step("prepareImages"):
            if doc.body is not None:
                _move_srcset_to_end(doc.body)
                _resolve_noscript_images(doc.body)
        with step("resolveStreamedContent"):
            _resolve_streamed_content(doc)
        if options.remove_images:
            _remove_all(doc.query_selector_all("img"))

        with step("findMainContent"):
            main_content = self._select_main_content(doc, options)
        if main_content is None:
            return None
        selector = _element_selector(main_content) if debug else ""

        with step("removeMetadataBlock"):
            if metadata.published or metadata.author:
                remove_metadata_block(main_content)
            _remove_all(main_content.query_selector_all("wbr"))
        # Before the removals, because CSS sidenotes use display:none.
        if options.standardize:
            with step("adoptExternalFootnotes"):
                _adopt_external_footnotes(main_content, doc.body)
            with step("standardizeFootnotesCallouts"):
                standardize_footnotes(main_content)
                standardize_callouts(main_content)

        if options.remove_small_images:
            with step("removeSmallImages"):
                remove_small_images(doc, self._small_images, debug)
        if options.remove_hidden_elements:
            with step("removeHiddenElements"):
                remove_hidden_elements(doc, debug, removals)
        # Before the selectors, which can remove the <h1> that anchors the label.
        if options.remove_content_patterns:
            with step("removeEyebrowLabel"):
                remove_eyebrow_label(main_content, debug, removals)
        if options.remove_exact_selectors or options.remove_partial_selectors:
            with step("removeBySelector"):
                remove_by_selector(
                    doc,
                    debug,
                    options.remove_exact_selectors,
                    options.remove_partial_selectors,
                    main_content,
                    removals,
                    not options.remove_hidden_elements,
                )
        if options.remove_low_scoring:
            with step("removeLowScoring"):
                score_and_remove(doc, debug, removals, main_content)
        if options.remove_content_patterns:
            with step("removeByContentPattern"):
                remove_by_content_pattern(
                    main_content, debug, self._url, metadata.title, metadata.description, removals
                )
        if options.standardize:
            with step("standardizeContent"):
                standardize_content(main_content, metadata, self._doc, debug)

        with step("resolveRelativeUrls"):
            _resolve_relative_urls(main_content, self._base_url())
        _deduplicate_images(main_content)
        if cover_url := _remove_cover_image(main_content, metadata.image):
            metadata.image = cover_url

        # Every step above is optional, so this is the one guaranteed sanitization.
        content = "" if strip_unsafe_elements(main_content) else main_content.outer_html
        profile = times if options.profile else None
        return _Extraction(content, _count_html_words(content), metadata, removals, selector, profile)

    def _select_main_content(self, doc: Document, options: DefuddleOptions) -> Element | None:
        found: Element | None = None
        if options.content_selector:
            try:
                found = doc.query_selector(options.content_selector)
            except SelectorError as error:
                logger.warning("Invalid content_selector, using auto-detection: %s", error)
        if found is None:
            found = _find_main_content(doc)
        if found is None:
            return None
        found = found.closest("[data-defuddle]") or found
        if found.node_name == "BODY":
            schema_text = _schema_text(self._schema_org_data)
            if schema_text and doc.body is not None:
                found = _find_element_by_schema_text(doc.body, schema_text) or found
        return found

    def _largest_hidden_content_selector(self) -> str | None:
        if self._doc.body is None:
            return None
        # Prepare the document as _extract does, so that the selector matches there.
        doc = self._doc.clone_node(True)
        _flatten_declarative_shadow_roots(doc)
        if doc.body is None:
            return None
        _resolve_noscript_images(doc.body)
        _resolve_streamed_content(doc)
        best: Element | None = None
        best_words = 0
        for el in doc.body.query_selector_all(HIDDEN_EXACT_SKIP_SELECTOR):
            if "math" in el.class_name:
                continue
            words = count_words(el.text_content)
            if words > best_words:
                best = el
                best_words = words
        return _element_selector(best) if best is not None and best_words >= 30 else None

    def _base_url(self) -> str:
        base = self._doc.query_selector("base[href]")
        href = base.get_attribute("href") if base else None
        if href:
            try:
                return parse_url(href, self._url).href
            except InvalidURL:
                pass
        return self._url

    def _fallback_body(self) -> str:
        """The sanitized body, for a page where extraction finds no content."""
        if self._doc.body is None:
            return ""
        body = self._doc.body.clone_node(True)
        assert isinstance(body, Element)
        if self.options.remove_images:
            _remove_all(body.query_selector_all("img"))
        else:
            _resolve_noscript_images(body)
        strip_unsafe_elements(body)
        container = self._doc.create_element("div")
        container.append_child(parse_html(self._doc, body.inner_html))
        _resolve_relative_urls(container, self._base_url())
        return container.inner_html

    def _sanitize_html(self, html: str) -> str:
        container = self._doc.create_element("div")
        container.append_child(parse_html(self._doc, html))
        if self.options.remove_images:
            _remove_all(container.query_selector_all("img"))
        strip_unsafe_elements(container)
        _resolve_relative_urls(container, self._base_url())
        standardize_extractor_output(container, self.options.debug)
        return container.inner_html


def defuddle(html: str, url: str = "", **kwargs: Any) -> DefuddleResult:
    """Extract the main content of ``html`` as Markdown. Keyword arguments are :class:`DefuddleOptions` fields."""
    return Defuddle(html, url=url, options=DefuddleOptions(**kwargs)).parse()


async def defuddle_async(html: str, url: str = "", **kwargs: Any) -> DefuddleResult:
    """Like :func:`defuddle`, but some site extractors also make network requests."""
    return await Defuddle(html, url=url, options=DefuddleOptions(**kwargs)).parse_async()
