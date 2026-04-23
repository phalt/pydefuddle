from bs4 import BeautifulSoup, Tag

from pydefuddle.constants import EXACT_SELECTORS, PARTIAL_SELECTORS
from pydefuddle.types import DebugRemoval


def _attrs_string(tag: Tag) -> str:
    parts = []
    classes = tag.get("class", [])
    if classes:
        parts.append(" ".join(classes) if isinstance(classes, list) else classes)
    id_val = tag.get("id", "")
    if id_val:
        parts.append(id_val if isinstance(id_val, str) else " ".join(id_val))
    return " ".join(parts)


def remove_by_exact_selectors(soup: BeautifulSoup, debug: bool = False) -> list[DebugRemoval]:
    removals = []
    for selector in EXACT_SELECTORS:
        try:
            found = soup.select(selector)
        except Exception:
            continue
        if found:
            if debug:
                removals.append(
                    DebugRemoval(
                        name="removeBySelector",
                        selector=selector,
                        reason="matched exact selector",
                        count=len(found),
                    )
                )
            for el in found:
                el.decompose()
    return removals


def remove_by_partial_selectors(soup: BeautifulSoup, debug: bool = False) -> list[DebugRemoval]:
    removals = []
    for pattern in PARTIAL_SELECTORS:
        matched = []
        for tag in soup.find_all(True):
            if not isinstance(tag, Tag):
                continue
            attrs = _attrs_string(tag)
            if attrs and pattern.search(attrs):
                matched.append(tag)
        if matched and debug:
            removals.append(
                DebugRemoval(
                    name="removeByPattern",
                    selector=pattern.pattern,
                    reason="matched partial selector pattern",
                    count=len(matched),
                )
            )
        for el in matched:
            # Only decompose if still in tree
            if el.parent:
                el.decompose()
    return removals
