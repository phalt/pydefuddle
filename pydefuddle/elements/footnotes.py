import re

from bs4 import BeautifulSoup, Tag

# Patterns for footnote reference links
_FN_REF_PATTERNS = [
    re.compile(r"^#fn[:\-_]?\d+", re.I),
    re.compile(r"^#_ftn\d+", re.I),  # Google Docs
    re.compile(r"^#ftnt\d+", re.I),  # Word
    re.compile(r"^#note[-_]?\d+", re.I),
    re.compile(r"^#footnote[-_]?\d+", re.I),
]

# Selectors for footnote container lists
_FOOTNOTE_LIST_SELECTORS = [
    "[class*='footnotes']",
    "#footnotes",
    ".footnotes",
    "section.footnotes",
    "[role='doc-endnotes']",
    ".endnotes",
    "#endnotes",
]


def _is_footnote_ref(href: str) -> bool:
    return any(p.match(href) for p in _FN_REF_PATTERNS)


def _find_existing_footnotes(soup: BeautifulSoup) -> Tag | None:
    for sel in _FOOTNOTE_LIST_SELECTORS:
        el = soup.select_one(sel)
        if el and isinstance(el, Tag):
            return el
    return None


def process_footnotes(soup: BeautifulSoup) -> None:
    existing = _find_existing_footnotes(soup)
    if existing:
        # Standardize existing footnote container
        _standardize_footnote_container(existing)
        return

    # Collect footnote references
    refs: list[tuple[str, Tag]] = []
    for a in soup.find_all("a", href=True):
        if not isinstance(a, Tag):
            continue
        href = str(a.get("href", ""))
        if _is_footnote_ref(href):
            refs.append((href, a))

    if not refs:
        return

    # Build a footnote list from anchors that are targets of these refs
    footnote_items: dict[str, str] = {}
    for href, ref_tag in refs:
        target_id = href.lstrip("#")
        target = soup.find(id=target_id)
        if target and isinstance(target, Tag):
            footnote_items[target_id] = target.get_text(strip=True)

    if not footnote_items:
        return

    # Create standardized footnote section
    section = soup.new_tag("div", id="footnotes")
    ol = soup.new_tag("ol")
    section.append(ol)
    for idx, (fn_id, text) in enumerate(footnote_items.items(), 1):
        li = soup.new_tag("li", id=f"fn:{idx}")
        li.string = text
        ol.append(li)

    soup.body.append(section) if soup.body else soup.append(section)


def _standardize_footnote_container(container: Tag) -> None:
    container["id"] = "footnotes"
    # Remove backreference links (↩, ↑, etc.)
    for a in container.find_all("a"):
        if not isinstance(a, Tag):
            continue
        text = a.get_text(strip=True)
        if text in {"↩", "↑", "↵", "↩︎", "⬆", "^", "return"}:
            a.decompose()
