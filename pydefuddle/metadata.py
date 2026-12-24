"""Port of upstream ``src/metadata.ts``."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from pydefuddle._js import JsRegExp, js_re, trim, utf16
from pydefuddle._url import parse_url
from pydefuddle.dom import Document, Element
from pydefuddle.utils import count_words


@dataclass
class MetaTagItem:
    name: str | None = None
    property: str | None = None
    content: str | None = None


@dataclass
class DefuddleMetadata:
    title: str = ""
    description: str = ""
    domain: str = ""
    favicon: str = ""
    image: str = ""
    language: str = ""
    published: str = ""
    author: str = ""
    site: str = ""
    schema_org_data: Any = None
    word_count: int = 0
    parse_time: float = 0


_WWW = js_re(r"/^www\./")


def extract_metadata(
    doc: Document, schema_org_data: Any, meta_tags: list[MetaTagItem], page_url: str = ""
) -> DefuddleMetadata:
    """``MetadataExtractor.extract``."""
    url = next((u for u in (page_url, doc.url) if u and u != "about:blank"), "")
    if not url:
        canonical = doc.query_selector('link[rel="canonical"]')
        url = (
            _get_meta_content(meta_tags, "property", "og:url")
            or _get_meta_content(meta_tags, "property", "twitter:url")
            or _get_schema_property(schema_org_data, "url")
            or _get_schema_property(schema_org_data, "mainEntityOfPage.url")
            or _get_schema_property(schema_org_data, "mainEntity.url")
            or _get_schema_property(schema_org_data, "WebSite.url")
            or (canonical is not None and canonical.get_attribute("href"))
            or ""
        )
    domain = ""
    if url:
        try:
            domain = _WWW.replace(parse_url(url).hostname or "", "")
        except ValueError:
            pass

    site_name = _get_site_name(schema_org_data, meta_tags)
    best_title = _get_best_title(doc, schema_org_data, meta_tags, domain, site_name)
    title, detected_site_name = _clean_title(best_title, site_name)
    author = _get_author(doc, schema_org_data, meta_tags)
    # A short single name suits as the site of a personal blog. A list of authors doesn't.
    author_as_site = "" if "," in author else author

    return DefuddleMetadata(
        title=title,
        description=_get_description(schema_org_data, meta_tags),
        domain=domain,
        favicon=_get_favicon(doc, url, meta_tags),
        image=_get_image(schema_org_data, meta_tags),
        language=_get_language(doc, schema_org_data, meta_tags),
        published=_get_published(doc, schema_org_data, meta_tags, url),
        author=author,
        site=site_name or detected_site_name or author_as_site or domain,
        schema_org_data=schema_org_data,
    )


def _text(el: Element | None) -> str:
    return trim(el.text_content) if el is not None else ""


def _unique(items: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(items))


_BRACES = js_re(r"/[{}]/")
_TEMPLATE_PATH = js_re(r"/^#[a-zA-Z_$][\w$]*(\.[\w$]+)+$/")
_LETTER_OR_DIGIT = js_re(r"/[\p{L}\p{N}]/u")


def _is_placeholder_value(s: str) -> bool:
    """True for unresolved templates such as ``{{title}}`` or ``#author.fullName``, and for text
    without letters or digits. A leading hashtag alone is real text.
    """
    return _BRACES.test(s) or _TEMPLATE_PATH.test(s) or not _LETTER_OR_DIGIT.test(s)


def _first_valid(thunks: Iterable[Callable[[], str]]) -> str:
    """The first usable value. Thunks, because walking the schema or the DOM is expensive."""
    for thunk in thunks:
        value = thunk()
        if value and not _is_placeholder_value(value):
            return value
    return ""


_LAST_FIRST = js_re(r"/(.*),\s(.*)/")
_TRAILING_COMMA = js_re(r"/,$/")
_SPACES = js_re(r"/\s+/g")
_AUTHOR_LABELS = ("author", "authors")


def _strip_name(part: str) -> str:
    return trim(_TRAILING_COMMA.replace(trim(part), ""))


def _first_last(name: str) -> str:
    """Turn ``Last, First`` into ``First Last``."""
    m = _LAST_FIRST.match(name)
    return f"{m[2]} {m[1]}" if m else trim(name)


def _get_author(doc: Document, schema_org_data: Any, meta_tags: list[MetaTagItem]) -> str:
    authors = _first_valid(
        [
            lambda: _get_meta_content(meta_tags, "name", "sailthru.author"),
            lambda: _get_meta_content(meta_tags, "property", "article:author"),
            lambda: _get_meta_content(meta_tags, "property", "author"),
            lambda: _get_meta_content(meta_tags, "name", "author"),
            lambda: _get_meta_content(meta_tags, "name", "byl"),
            lambda: _get_meta_content(meta_tags, "name", "authorList"),
        ]
    )
    if authors:
        cleaned = _clean_author_string(authors)
        if cleaned:
            return cleaned

    # Research papers
    for attr, key in (("name", "citation_author"), ("property", "dc.creator")):
        names = [s for s in _get_meta_contents(meta_tags, attr, key) if not _is_placeholder_value(s)]
        if names:
            return ", ".join(map(_first_last, names))

    schema_authors = _get_schema_property(schema_org_data, "author.name") or _get_schema_property(
        schema_org_data, "author.[].name"
    )
    parts = [p for p in map(_strip_name, schema_authors.split(",")) if p and not _is_placeholder_value(p)]
    if parts:
        return ", ".join(_unique(parts)[:10])

    # Before `.author`, so that a container that wraps a bio doesn't add the bio's text.
    rel_authors = doc.query_selector_all('a[rel~="author"], address[rel~="author"]')
    if 0 < len(rel_authors) <= 3:
        rel_names = []
        for el in rel_authors:
            text = _visible_text(el)
            is_name = text.lower() not in _AUTHOR_LABELS and not _is_placeholder_value(text)
            if text and len(utf16(text)) < 100 and is_name:
                rel_names.append(text)
        if rel_names:
            return ", ".join(_unique(rel_names))

    collected: list[str] = []
    # Too many matches for a selector mean testimonials, comments or contributor lists.
    for selector, max_matches in (
        ('[itemprop="author"]', None),
        (".author", 3),
        ('[href*="/author/"]', 3),
        (".authors a", 3),
    ):
        matches = doc.query_selector_all(selector)
        if max_matches and len(matches) > max_matches:
            continue
        for el in matches:
            for part in _get_author_name(el).split(","):
                name = _strip_name(_SPACES.replace(part, " "))
                if name and name.lower() not in _AUTHOR_LABELS and not _is_placeholder_value(name):
                    collected.append(name)
    if collected:
        unique = _unique(collected)
        # Drop entries that contain a shorter entry
        unique = [a for a in unique if not any(b != a and b in a for b in unique)]
        return ", ".join(unique[:10])

    h1 = doc.query_selector("h1")
    return _get_author_near_heading(h1) if h1 is not None else ""


def _get_author_near_heading(h1: Element) -> str:
    # Names next to a date
    sibling = h1.next_element_sibling
    for _ in range(3):
        if sibling is None:
            break
        sibling_text = _text(sibling)
        # Children are checked one by one too, because the combined text can lack word boundaries.
        children = sibling.query_selector_all("p, time")
        has_date_child = any(parse_date_text(_text(el)) for el in children)
        if has_date_child or parse_date_text(sibling_text):
            links = sibling.query_selector_all("a")
            # More than one link means a category or tag list, not a byline.
            if len(links) == 1:
                link_text = _text(links[0]).replace("\xa0", " ")
                if 0 < len(utf16(link_text)) < 100 and not parse_date_text(link_text):
                    return link_text
            # The length limit keeps article sections from being read as bylines.
            if has_date_child and len(utf16(sibling_text)) < 300:
                for p in children:
                    if p.tag_name != "P":
                        continue
                    p_text = _text(p).replace("\xa0", " ")
                    if 0 < len(utf16(p_text)) < 150 and not parse_date_text(p_text):
                        return p_text
        sibling = sibling.next_element_sibling

    # "By ..." near the heading or near its ancestors
    scope: Element | None = h1
    for _ in range(3):
        if scope is None:
            break
        for direction in ("previous_element_sibling", "next_element_sibling"):
            candidate = getattr(scope, direction)
            for _ in range(3):
                if candidate is None:
                    break
                byline = _extract_byline(candidate)
                if byline:
                    return byline
                candidate = getattr(candidate, direction)
        scope = scope.parent_element
    return ""


_BYLINE = js_re(r"/^By\s+([A-Z].+)$/i")


def _extract_byline(el: Element) -> str | None:
    for candidate in [el, *el.query_selector_all("p, span, address")]:
        text = _text(candidate).replace("\xa0", " ")
        if 0 < len(utf16(text)) < 50:
            m = _BYLINE.match(text)
            if m:
                return trim(m[1])
    return None


_BY_PREFIX = js_re(r"/^by\s+/i")
_AUTHOR_URL = js_re(r"/\(?\s*https?:\/\/\S+\s*\)?/gi")
_AND = js_re(r"/,?\s+and\s+/gi")
_TRAILING_SEPARATOR = js_re(r"/\s*[-–—|]\s*$/g")


def _clean_author_string(s: str) -> str:
    s = _BY_PREFIX.replace(s, "")
    s = _AUTHOR_URL.replace(s, "")
    s = _AND.replace(s, ", ")
    s = _TRAILING_SEPARATOR.replace(s, "")
    return trim(s)


def _get_site_name(schema_org_data: Any, meta_tags: list[MetaTagItem]) -> str:
    candidate = _first_valid(
        [
            lambda: _get_schema_property(schema_org_data, "publisher.name"),
            lambda: _get_meta_content(meta_tags, "property", "og:site_name"),
            lambda: _get_meta_content(meta_tags, "name", "og:site_name"),
            lambda: _get_schema_property(schema_org_data, "WebSite.name"),
            lambda: _get_schema_property(schema_org_data, "sourceOrganization.name"),
            lambda: _get_meta_content(meta_tags, "name", "copyright"),
            lambda: _get_schema_property(schema_org_data, "copyrightHolder.name"),
            lambda: _get_schema_property(schema_org_data, "isPartOf.name"),
            lambda: _get_meta_content(meta_tags, "name", "application-name"),
        ]
    )
    # Some pages set og:site_name to the full page title.
    return "" if count_words(candidate) > 6 else candidate


_LAST_LABEL = js_re(r"/\.[^.]+$/")
_NOT_ALNUM = js_re(r"/[^a-z0-9]/g")


def _get_best_title(
    doc: Document, schema_org_data: Any, meta_tags: list[MetaTagItem], domain: str, site_name: str
) -> str:
    candidates = [
        _get_meta_content(meta_tags, "property", "og:title"),
        _get_meta_content(meta_tags, "name", "twitter:title"),
        _get_schema_property(schema_org_data, "headline"),
        _get_meta_content(meta_tags, "name", "title"),
        _get_meta_content(meta_tags, "name", "sailthru.title"),
        _text(doc.query_selector("title")),
        _text(doc.query_selector("h1")),
    ]
    candidates = [c for c in candidates if c and not _is_placeholder_value(c)]
    if not candidates:
        return ""

    author = _get_meta_content(meta_tags, "property", "author") or _get_meta_content(meta_tags, "name", "author")
    identifiers = {trim(author).lower(), trim(site_name).lower()} - {""}
    domain_norm = _NOT_ALNUM.replace(_LAST_LABEL.replace(domain, "").lower(), "")

    def is_site_identifier(candidate: str) -> bool:
        norm = trim(candidate).lower()
        return norm in identifiers or bool(domain_norm and _NOT_ALNUM.replace(norm, "") == domain_norm)

    return next((c for c in candidates if not is_site_identifier(c)), candidates[0])


_SEPARATORS = r"[|\-–—/·]"
_REGEX_SPECIAL = js_re(r"/[.*+?^${}()|[\]\\]/g")
_ALL_SEPARATORS = js_re(rf"\s+{_SEPARATORS}\s+", "g")
_STRONG_SEPARATORS = js_re(r"/\s+([|/·])\s+/g")
_DASH_SEPARATORS = js_re(r"/\s+[-–—]\s+/g")


def _clean_title(title: str, site_name: str) -> tuple[str, str]:
    """Remove the site name from the title. Returns the title and the detected site name."""
    if not title:
        return title, ""

    # A site name that equals the title or is very long is broken metadata.
    if site_name and site_name.lower() != title.lower() and count_words(site_name) <= 6:
        escaped = _REGEX_SPECIAL.replace(site_name, r"\$&")
        for pattern in (rf"\s*{_SEPARATORS}\s*{escaped}\s*$", rf"^\s*{escaped}\s*{_SEPARATORS}\s*"):
            regex = JsRegExp(pattern, "i")
            if regex.test(title):
                return trim(regex.replace(title, "")), site_name

        # The title can hold a short form of the site name: "MDN" for "MDN Web Docs".
        # Short segments next to it are breadcrumbs: "CORS - HTTP | MDN" gives "CORS".
        site_lower = site_name.lower()
        spans = [m.span() for m in _ALL_SEPARATORS.finditer(title)]
        if spans:
            last_segment = trim(title[spans[-1][1] :]).lower()
            if last_segment and last_segment in site_lower:
                cut = spans[-1][0]
                for start, end in reversed(spans[:-1]):
                    if count_words(trim(title[end:cut])) > 3:
                        break
                    cut = start
                return trim(title[:cut]), site_name

            first_segment = trim(title[: spans[0][0]]).lower()
            if first_segment and first_segment in site_lower:
                cut = spans[0][1]
                for start, end in spans[1:]:
                    if count_words(trim(title[cut:start])) > 3:
                        break
                    cut = end
                return trim(title[cut:]), site_name

    # Without a known site name, a short segment at one end is probably the site. Dashes are common
    # inside titles, so they get stricter limits.
    return (
        _try_separator_split(title, _STRONG_SEPARATORS, lambda t, s: s <= 3 and t >= 2 and t >= s * 2)
        or _try_separator_split(title, _DASH_SEPARATORS, lambda t, s: s <= 2 and t >= 2 and t > s, suffix_only=True)
        or (trim(title), "")
    )


def _try_separator_split(
    title: str, pattern: JsRegExp, guard: Callable[[int, int], bool], suffix_only: bool = False
) -> tuple[str, str] | None:
    spans = [m.span() for m in pattern.finditer(title)]
    if not spans:
        return None
    start, end = spans[-1]
    kept, site = trim(title[:start]), trim(title[end:])
    if guard(count_words(kept), count_words(site)):
        return kept, site
    if not suffix_only:
        start, end = spans[0]
        site, kept = trim(title[:start]), trim(title[end:])
        if guard(count_words(kept), count_words(site)):
            return kept, site
    return None


def _get_description(schema_org_data: Any, meta_tags: list[MetaTagItem]) -> str:
    return _first_valid(
        [
            lambda: _get_meta_content(meta_tags, "name", "description"),
            lambda: _get_meta_content(meta_tags, "property", "description"),
            lambda: _get_meta_content(meta_tags, "property", "og:description"),
            lambda: _get_schema_property(schema_org_data, "description"),
            lambda: _get_meta_content(meta_tags, "name", "twitter:description"),
            lambda: _get_meta_content(meta_tags, "name", "sailthru.description"),
        ]
    )


def _get_image(schema_org_data: Any, meta_tags: list[MetaTagItem]) -> str:
    return (
        _get_meta_content(meta_tags, "property", "og:image")
        or _get_meta_content(meta_tags, "name", "twitter:image")
        or _get_schema_property(schema_org_data, "image.url")
        or _get_meta_content(meta_tags, "name", "sailthru.image.full")
    )


def _get_language(doc: Document, schema_org_data: Any, meta_tags: list[MetaTagItem]) -> str:
    root = doc.document_element
    http_equiv = doc.query_selector('meta[http-equiv="Content-Language" i]')
    language = (
        trim((root is not None and root.get_attribute("lang")) or "")
        or _get_meta_content(meta_tags, "name", "content-language")
        or _get_meta_content(meta_tags, "property", "og:locale")
        or trim((http_equiv is not None and http_equiv.get_attribute("content")) or "")
        or _get_schema_property(schema_org_data, "inLanguage")
    )
    # og:locale uses en_US, BCP 47 uses en-US.
    return language.replace("_", "-")


_HTTP = js_re(r"/^https?:\/\//")


def _get_favicon(doc: Document, base_url: str, meta_tags: list[MetaTagItem]) -> str:
    icon = _get_meta_content(meta_tags, "property", "og:image:favicon")
    if icon:
        return icon
    for selector in ("link[rel='icon']", "link[rel='shortcut icon']"):
        link = doc.query_selector(selector)
        href = link.get_attribute("href") if link is not None else None
        if href:
            return href
    if _HTTP.test(base_url):
        try:
            return parse_url("/favicon.ico", base_url).href
        except ValueError:
            pass
    return ""


def _get_published(doc: Document, schema_org_data: Any, meta_tags: list[MetaTagItem], url: str) -> str:
    def abbr_title() -> str:
        abbr = doc.query_selector('abbr[itemprop="datePublished"]')
        return trim((abbr is not None and abbr.get_attribute("title")) or "")

    result = _first_valid(
        [
            lambda: _get_schema_property(schema_org_data, "datePublished"),
            lambda: _get_meta_content(meta_tags, "name", "publishDate"),
            lambda: _get_meta_content(meta_tags, "property", "article:published_time"),
            abbr_title,
            lambda: _get_time_element(doc, url),
            lambda: _get_meta_content(meta_tags, "name", "sailthru.date"),
        ]
    )
    h1 = doc.query_selector("h1")
    if result or h1 is None:
        return result

    def scan(direction: str, children_only: bool) -> str:
        sibling = getattr(h1, direction)
        for _ in range(3):
            if sibling is None:
                break
            # Children first, because the combined text can lack word boundaries.
            for child in sibling.query_selector_all("p, time"):
                if parsed := parse_date_text(_text(child)):
                    return parsed
            if not children_only and (parsed := parse_date_text(_text(sibling))):
                return parsed
            sibling = getattr(sibling, direction)
        return ""

    # Loose text above the title is navigation, such as "Blog | March 1, 2026".
    return scan("next_element_sibling", False) or scan("previous_element_sibling", True)


def _get_meta_content(meta_tags: list[MetaTagItem], attr: str, value: str) -> str:
    return next(iter(_get_meta_contents(meta_tags, attr, value)), "")


def _get_meta_contents(meta_tags: list[MetaTagItem], attr: str, value: str) -> list[str]:
    value = value.lower()
    return [
        trim(tag.content or "")
        for tag in meta_tags
        if ((tag.name if attr == "name" else tag.property) or "").lower() == value
    ]


def _get_time_element(doc: Document, url: str) -> str:
    for el in doc.query_selector_all("time"):
        if _is_linked_to_other_page(el, url):
            continue
        content = trim(el.get_attribute("datetime") or "") or _text(el)
        if content:
            return content
    return ""


_TRAILING_SLASHES = js_re(r"/\/+$/")


def _is_linked_to_other_page(el: Element, page_url: str) -> bool:
    """True inside a link to another page of the same site, such as a related-post card.

    The date of such a card is not the date of this article. A link to another site can still
    describe this article, for example its thread on social media.
    """
    anchor = el.closest("a[href]") if page_url else None
    href = trim(anchor.get_attribute("href") or "") if anchor is not None else ""
    if not href or href.startswith("#"):
        return False
    try:
        target, current = parse_url(href, page_url), parse_url(page_url)
    except ValueError:
        return False
    if target.origin != current.origin:
        return False
    return _TRAILING_SLASHES.replace(target.pathname, "") != _TRAILING_SLASHES.replace(current.pathname, "")


_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_MONTH_NUMBERS = {name.lower(): f"{i:02}" for i, name in enumerate(_MONTHS.split("|"), 1)}
_DAY_MONTH_YEAR = js_re(rf"\b(\d{{1,2}})\s+({_MONTHS})\s+(\d{{4}})\b", "i")
_MONTH_DAY_YEAR = js_re(rf"\b({_MONTHS})\s+(\d{{1,2}}),?\s+(\d{{4}})\b", "i")


def parse_date_text(text: str) -> str:
    """Find an English date in the text. Returns an ISO 8601 time, or an empty string."""
    if m := _DAY_MONTH_YEAR.match(text):
        day, month, year = m.groups()
    elif m := _MONTH_DAY_YEAR.match(text):
        month, day, year = m.groups()
    else:
        return ""
    return f"{year}-{_MONTH_NUMBERS[month.lower()]}-{day.zfill(2)}T00:00:00+00:00"


def _collapsed_text(el: Element) -> str:
    return trim(_SPACES.replace(el.text_content, " "))


def _visible_clone(el: Element) -> Element:
    clone = el.clone_node(True)
    assert isinstance(clone, Element)
    for hidden in clone.query_selector_all("script, style, noscript"):
        hidden.remove()
    return clone


def _visible_text(el: Element) -> str:
    return _collapsed_text(_visible_clone(el))


def _get_author_name(el: Element) -> str:
    """The name in an author card, which often holds the role and an avatar too."""
    clone = _visible_clone(el)
    text = _collapsed_text(clone)
    if not text:
        return ""
    for child in clone.query_selector_all("span, a, p"):
        child_text = _collapsed_text(child)
        if 2 <= len(utf16(child_text)) <= 50 and child_text != text:
            return child_text
    return text if len(utf16(text)) <= 100 else ""


_INTEGER_KEY = js_re(r"/^(0|[1-9]\d{0,9})$/")


def _js_string(value: Any) -> str:
    """``String(value)`` for a JSON value."""
    if isinstance(value, str):
        return value
    if value is None or isinstance(value, bool):
        return {None: "null", True: "true", False: "false"}[value]
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    if isinstance(value, list):
        return ",".join("" if v is None else _js_string(v) for v in value)
    return "[object Object]" if isinstance(value, dict) else str(value)


def _js_values(data: dict[str, Any]) -> list[Any]:
    """The values in the order of ``for (key in data)``, which puts integer keys first."""
    integers = sorted((k for k in data if _INTEGER_KEY.test(k)), key=int)
    return [data[k] for k in dict.fromkeys([*integers, *data])]


def _is_truthy(value: Any) -> bool:
    # Empty lists and objects are truthy in JavaScript.
    return isinstance(value, (list, dict)) or bool(value)


def _search_schema(data: Any, props: list[str], is_exact_match: bool) -> list[Any]:
    if isinstance(data, str):
        return [] if props else [data]

    if isinstance(data, list):
        if not props and all(isinstance(v, (str, int, float)) and not isinstance(v, bool) for v in data):
            return [_js_string(v) for v in data]
        return [r for item in data for r in _search_schema(item, props, is_exact_match)]

    if not isinstance(data, dict):
        return []
    if not props or not props[0]:
        name = data.get("name")
        return [name] if _is_truthy(name) else []
    if props[0] in data:
        return _search_schema(data[props[0]], props[1:], True)
    if is_exact_match:
        return []
    return [
        r for value in _js_values(data) if isinstance(value, (dict, list)) for r in _search_schema(value, props, False)
    ]


def _get_schema_property(schema_org_data: Any, path: str) -> str:
    """The values at a dotted path, joined with commas. Falls back to any depth in the data."""
    if not _is_truthy(schema_org_data):
        return ""
    props = path.split(".")
    results = _search_schema(schema_org_data, props, True) or _search_schema(schema_org_data, props, False)
    # JavaScript sets compare objects by identity.
    unique = {id(r) if isinstance(r, (dict, list)) else (isinstance(r, bool), r): r for r in results if _is_truthy(r)}
    return ", ".join(map(_js_string, unique.values()))
