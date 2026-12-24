"""Port of upstream ``src/removals/hidden.ts``."""

from pydefuddle._js import js_re
from pydefuddle.dom import Document, Element, Node
from pydefuddle.types import DebugRemoval
from pydefuddle.utils import text_preview
from pydefuddle.utils.dom import has_responsive_show_class

_HIDDEN_STYLE = js_re(
    r"/(?:^|;\s*)(?:display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0)(?:\s*;|\s*$)/i",
)
_SPACES = js_re(r"/\s+/")


def _math_and_ancestors(doc: Document) -> set[Node]:
    """Elements to keep. Some sites hide MathML and show an image instead, and we need the MathML."""
    ancestors: set[Node] = set()
    for el in doc.query_selector_all("math, [data-mathml], .katex-mathml"):
        node = el.parent_node
        while node is not None and node not in ancestors:
            ancestors.add(node)
            node = node.parent_node
    return ancestors.union(doc.query_selector_all("math"))


def _hidden_reason(element: Element) -> str | None:
    style = element.get_attribute("style")
    if style and _HIDDEN_STYLE.test(style):
        if "display" in style:
            return "display:none"
        return "visibility:hidden" if "visibility" in style else "opacity:0"

    class_name = element.class_name
    if not class_name or has_responsive_show_class(class_name):
        return None
    for token in _SPACES.split(class_name):
        # empty:hidden only hides elements matching :empty.
        if token.endswith(":hidden") and "empty" in token.split(":") and not element.matches(":empty"):
            continue
        # Tailwind arbitrary variants such as "[&_.class]:hidden" depend on state, so they don't count.
        if token in ("hidden", "invisible") or ("[" not in token and token.endswith((":hidden", ":invisible"))):
            return f"class:{token}"
    return None


def remove_hidden_elements(doc: Document, debug: bool, debug_removals: list[DebugRemoval] | None = None) -> None:
    keep = _math_and_ancestors(doc)
    to_remove: list[tuple[Element, str]] = []
    for element in doc.query_selector_all("*"):
        if element not in keep and (reason := _hidden_reason(element)):
            to_remove.append((element, reason))

    for element, reason in to_remove:
        if debug and debug_removals is not None:
            debug_removals.append(DebugRemoval("removeHiddenElements", reason=reason, text=text_preview(element)))
        element.remove()
