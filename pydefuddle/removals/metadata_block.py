"""Port of upstream ``src/removals/metadata-block.ts``."""

from pydefuddle._js import js_re, utf16
from pydefuddle.dom import Element
from pydefuddle.utils import trimmed_text

_MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?"
    r"|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
# Matches "March 24, 2026", "24 March 2026" and "2026-04-07".
_DATE = js_re(
    r"\b(?:"
    + _MONTH
    + r"\s+\d{1,2}[\s,]+\d{4}|\d{1,2}(?:st|nd|rd|th)?\s+"
    + _MONTH
    + r"\s+\d{4}|\d{4}[-/]\d{1,2}[-/]\d{1,2})\b",
    "i",
)


def remove_metadata_block(main_content: Element) -> None:
    """Remove a short block with a date next to the h1. Call it only if metadata has a date or author."""
    content_h1 = main_content.query_selector("h1")
    if content_h1 is None:
        return
    sibling = content_h1.next_element_sibling
    for _ in range(3):
        if sibling is None:
            return
        text = trimmed_text(sibling)
        if 0 < len(utf16(text)) < 300 and (
            _DATE.test(text) or any(_DATE.test(trimmed_text(el)) for el in sibling.query_selector_all("p, time"))
        ):
            sibling.remove()
            return
        sibling = sibling.next_element_sibling
