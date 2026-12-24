"""Port of upstream ``src/frontmatter.ts``."""

import re

from pydefuddle._js import WHITESPACE
from pydefuddle.types import DefuddleResult
from pydefuddle.utils import CJK_CHAR_RANGES, count_words

_MAX_DESCRIPTION_WORDS = 300
_WORD = re.compile(rf"[{CJK_CHAR_RANGES}]|[^\x00-\x20{CJK_CHAR_RANGES}]+")


def _truncate_words(text: str, count: int) -> str:
    for i, word in enumerate(_WORD.finditer(text)):
        if i == count:
            return text[: word.start()].rstrip(WHITESPACE) + "…"
    return text


def _quoted(text: str) -> str:
    return '"' + text.replace('"', '\\"').replace("\n", " ") + '"'


def build_frontmatter(result: DefuddleResult, source_url: str = "") -> str:
    """A YAML frontmatter block with the metadata that the page has."""
    description = result.description
    if count_words(description) > _MAX_DESCRIPTION_WORDS:
        description = _truncate_words(description, _MAX_DESCRIPTION_WORDS)
    values = [
        ("title", result.title and _quoted(result.title)),
        ("author", result.author and _quoted(result.author)),
        ("site", result.site_title and _quoted(result.site_title)),
        ("published", result.published),
        ("source", source_url and f'"{source_url}"'),
        ("domain", result.domain and f'"{result.domain}"'),
        ("language", result.language and f'"{result.language}"'),
        ("description", description and _quoted(description)),
        ("word_count", result.word_count),
    ]
    lines = "".join(f"{name}: {value}\n" for name, value in values if value)
    return f"---\n{lines}---\n\n"
