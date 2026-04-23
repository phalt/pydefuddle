from bs4 import BeautifulSoup, Tag

from pydefuddle.constants import CONTENT_INDICATORS, NON_CONTENT_INDICATORS
from pydefuddle.types import DebugRemoval


def _word_count(text: str) -> int:
    return len(text.split())


def _link_density(tag: Tag) -> float:
    total_text = tag.get_text(" ", strip=True)
    total_words = _word_count(total_text)
    if total_words == 0:
        return 0.0
    link_words = sum(_word_count(a.get_text(" ", strip=True)) for a in tag.find_all("a"))
    return link_words / total_words


def score_element(tag: Tag) -> float:
    text = tag.get_text(" ", strip=True)
    word_count = _word_count(text)

    if word_count < 25:
        return 0.0

    density = _link_density(tag)
    # Heavy penalty for high link density (navigation-like content)
    if density > 0.8:
        return -50.0

    score = float(word_count) * (1.0 - density**2)

    # Comma bonus — indicates prose rather than lists of links
    commas = text.count(",")
    score += min(commas, 10) * 5

    # Paragraph bonus
    paragraphs = tag.find_all("p")
    score += len(paragraphs) * 10

    # Class/id signals
    classes = " ".join(tag.get("class", []) if isinstance(tag.get("class"), list) else [tag.get("class", "")])
    id_val = tag.get("id", "") or ""
    attrs = (classes + " " + id_val).lower()

    for indicator in CONTENT_INDICATORS:
        if indicator in attrs:
            score += 50
            break

    for indicator in NON_CONTENT_INDICATORS:
        if indicator in attrs:
            score -= 100
            break

    return score


def find_content_element(soup: BeautifulSoup) -> Tag | None:
    # Priority 1: semantic elements
    for selector in ["main", "article", "[role='main']"]:
        el = soup.select_one(selector)
        if el and isinstance(el, Tag):
            text = el.get_text(" ", strip=True)
            if len(text.split()) >= 50:
                return el

    # Priority 2: score all block-level candidates
    candidates: list[tuple[float, Tag]] = []
    for tag in soup.find_all(["div", "section", "article", "main"]):
        if not isinstance(tag, Tag):
            continue
        # Skip tiny or deeply-nested wrappers
        if len(str(tag)) < 200:
            continue
        s = score_element(tag)
        if s > 0:
            candidates.append((s, tag))

    if not candidates:
        return None

    candidates.sort(key=lambda x: x[0], reverse=True)
    return candidates[0][1]


def remove_low_scoring(soup: BeautifulSoup, content_el: Tag | None, debug: bool = False) -> list[DebugRemoval]:
    removals = []
    removed = 0
    for tag in soup.find_all(["div", "section", "aside", "span"]):
        if not isinstance(tag, Tag) or not tag.parent:
            continue
        # Never remove an ancestor or descendant of the identified content element
        if content_el is not None:
            if tag is content_el or tag in content_el.parents or content_el in tag.parents:
                continue
        s = score_element(tag)
        if s < 0:
            tag.decompose()
            removed += 1

    if removed and debug:
        removals.append(
            DebugRemoval(
                name="scoreAndRemove",
                selector="div,section,aside,span",
                reason="score below 0",
                count=removed,
            )
        )
    return removals
