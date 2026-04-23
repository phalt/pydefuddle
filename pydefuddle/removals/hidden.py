import re

from bs4 import BeautifulSoup, Tag

from pydefuddle.types import DebugRemoval

_HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0", re.I)
_TAILWIND_HIDDEN = re.compile(r"\bhidden\b")

# Elements where display:none is used for accessibility (keep them)
_MATH_TAGS = {"math", "annotation", "semantics"}


def _is_math_related(tag: Tag) -> bool:
    if tag.name in _MATH_TAGS:
        return True
    classes = " ".join(tag.get("class", []) if isinstance(tag.get("class"), list) else [])
    return bool(re.search(r"math|katex|latex|mjx", classes, re.I))


def remove_hidden_elements(soup: BeautifulSoup, debug: bool = False) -> list[DebugRemoval]:
    removed = 0
    for tag in soup.find_all(True):
        if not isinstance(tag, Tag) or not tag.parent:
            continue
        if _is_math_related(tag):
            continue

        style = tag.get("style", "") or ""
        if isinstance(style, list):
            style = " ".join(style)

        classes = " ".join(tag.get("class", []) if isinstance(tag.get("class"), list) else [tag.get("class", "")])

        hidden = False
        if _HIDDEN_STYLE.search(style):
            hidden = True
        elif _TAILWIND_HIDDEN.search(classes) and "sm:" not in classes and "md:" not in classes:
            hidden = True
        elif tag.get("hidden") is not None:
            hidden = True
        elif tag.get("aria-hidden") == "true":
            # Only remove aria-hidden elements that have no meaningful content children
            if not tag.find(["img", "svg", "video", "audio", "iframe"]):
                hidden = True

        if hidden:
            tag.decompose()
            removed += 1

    removals = []
    if removed and debug:
        removals.append(
            DebugRemoval(
                name="removeHiddenElements",
                selector="*[style*=display:none],[hidden],[aria-hidden=true],.hidden",
                reason="element is hidden from users",
                count=removed,
            )
        )
    return removals
