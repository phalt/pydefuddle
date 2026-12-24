"""Upstream's constants, loaded from ``data/constants.json``.

``make sync-upstream`` regenerates the JSON file from the pinned upstream release. Don't edit it.
"""

import json
from importlib.resources import files
from typing import Any

from pydefuddle._js import js_re


def _decode(value: Any) -> Any:
    if isinstance(value, dict):
        if value.keys() == {"set"}:
            return frozenset(value["set"])
        if value.keys() == {"regex", "flags"}:
            return js_re(value["regex"], value["flags"])
    return value


_RAW = json.loads((files("pydefuddle") / "data" / "constants.json").read_text(encoding="utf-8"))
_C = {name: _decode(value) for name, value in _RAW.items()}

ENTRY_POINT_ELEMENTS: list[str] = _C["ENTRY_POINT_ELEMENTS"]
BLOCK_ELEMENTS_SELECTOR: str = _C["BLOCK_ELEMENTS_SELECTOR"]
BLOCK_ELEMENTS_SET: frozenset[str] = _C["BLOCK_ELEMENTS_SET"]
BLOCK_LEVEL_ELEMENTS: frozenset[str] = _C["BLOCK_LEVEL_ELEMENTS"]
PRESERVE_ELEMENTS: frozenset[str] = _C["PRESERVE_ELEMENTS"]
INLINE_ELEMENTS: frozenset[str] = _C["INLINE_ELEMENTS"]
CONTENT_ELEMENT_SELECTOR: str = _C["CONTENT_ELEMENT_SELECTOR"]
HIDDEN_EXACT_SELECTOR: str = _C["HIDDEN_EXACT_SELECTOR"]
HIDDEN_EXACT_SKIP_SELECTOR: str = _C["HIDDEN_EXACT_SKIP_SELECTOR"]
EXACT_SELECTORS_JOINED: str = _C["EXACT_SELECTORS_JOINED"]
TEST_ATTRIBUTES_SELECTOR: str = _C["TEST_ATTRIBUTES_SELECTOR"]
PARTIAL_SELECTORS: list[str] = _C["PARTIAL_SELECTORS"]
PARTIAL_SELECTORS_REGEX = js_re("|".join(PARTIAL_SELECTORS), "i")
PARTIAL_SELECTORS_ANCHORED_REGEX = js_re(f"^(?:{'|'.join(PARTIAL_SELECTORS)})$", "i")
FOOTNOTE_INLINE_REFERENCES: str = _C["FOOTNOTE_INLINE_REFERENCES"]
FOOTNOTE_LIST_SELECTORS: str = _C["FOOTNOTE_LIST_SELECTORS"]
ALLOWED_EMPTY_ELEMENTS: frozenset[str] = _C["ALLOWED_EMPTY_ELEMENTS"]
ALLOWED_ATTRIBUTES: frozenset[str] = _C["ALLOWED_ATTRIBUTES"]
ALLOWED_ATTRIBUTES_DEBUG: frozenset[str] = _C["ALLOWED_ATTRIBUTES_DEBUG"]
TAILWIND_COLORS: dict[str, dict[str, str]] = _C["TAILWIND_COLORS"]
TAILWIND_SPECIAL: dict[str, str] = _C["TAILWIND_SPECIAL"]
TW_COLOR_CLASS_RE = _C["TW_COLOR_CLASS_RE"]
TW_SPECIAL_CLASS_RE = _C["TW_SPECIAL_CLASS_RE"]
TW_ARBITRARY_RE = _C["TW_ARBITRARY_RE"]
