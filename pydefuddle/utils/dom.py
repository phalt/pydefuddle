"""Port of upstream ``src/utils/dom.ts``."""

import re

from pydefuddle._js import js_re
from pydefuddle.dom import Document, DocumentFragment, Element, Node, parse_fragment


def transfer_content(source: Node, target: Node) -> None:
    """Replace the children of ``target`` with the children of ``source``."""
    target.replace_children(*source.child_nodes)


def decode_html_entities(text: str) -> str:
    return parse_fragment(None, text, "textarea").text_content


def escape_html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


_RESPONSIVE_SHOW = js_re(r"/^(sm|md|lg|xl|2xl|min-\[|max-\[):(?:block|flex|grid|inline|table|contents)/")
_SPACES = js_re(r"/\s+/")


def has_responsive_show_class(class_name: str) -> bool:
    """True for responsive Tailwind show utilities such as ``sm:block``, visible at some widths."""
    return any(_RESPONSIVE_SHOW.test(t) for t in _SPACES.split(class_name))


_URL_IGNORED = js_re(r"/[\s\u0000-\u001F]+/g")


def is_dangerous_url(url: str, allow_inline_image: bool = True) -> bool:
    """True for ``javascript:``, ``blob:`` and ``data:`` URLs, except ``data:image/`` when allowed."""
    normalized = _URL_IGNORED.replace(url, "").lower()
    if normalized.startswith(("javascript:", "blob:")):
        return True
    if normalized.startswith("data:"):
        return not (allow_inline_image and normalized.startswith("data:image/"))
    return False


# Keep this set in sync with _UNSAFE_ELEMENT_SELECTOR.
_UNSAFE_ELEMENT_TAGS = frozenset(
    "SCRIPT STYLE NOSCRIPT TEMPLATE FRAME FRAMESET OBJECT EMBED APPLET BASE "
    "ANIMATE SET ANIMATEMOTION ANIMATETRANSFORM ANIMATECOLOR DISCARD".split()
)
# Keep iframes for embeds and math scripts for LaTeX. Styles can load remote resources, and
# SMIL can change sanitized URLs. Templates hide content from descendant traversal.
_UNSAFE_ELEMENT_SELECTOR = (
    'script:not([type^="math/"]), style, noscript, template, frame, frameset, object, embed, applet, base, '
    "animate, set, animatemotion, animatetransform, animatecolor, discard, "
    "animateMotion, animateTransform, animateColor, math title"
)
_URL_ATTRIBUTES = frozenset(["href", "src", "action", "formaction", "xlink:href"])


def _is_unsafe_element(el: Element) -> bool:
    tag = el.tag_name.upper()
    if tag == "SCRIPT":
        return not (el.get_attribute("type") or "").lower().startswith("math/")
    if tag == "TITLE":
        return el.closest("math") is not None
    return tag in _UNSAFE_ELEMENT_TAGS


def strip_unsafe_elements(root: Element) -> bool:
    """Remove unsafe descendants and attributes. True if the root must not be serialized."""
    unsafe_root = _is_unsafe_element(root)
    if unsafe_root:
        root.attributes.clear()
        root.replace_children()
        if root.content is not None:
            root.content.replace_children()

    for el in root.query_selector_all(_UNSAFE_ELEMENT_SELECTOR):
        el.remove()

    for el in [root, *root.query_selector_all("*")]:
        for name, value in list(el.attributes.items()):
            lower = name.lower()
            if lower.startswith("on") or lower == "srcdoc":
                del el.attributes[name]
            elif lower in _URL_ATTRIBUTES:
                # SVG data URLs can run scripts in iframes.
                allow_inline_image = not (lower == "src" and el.tag_name.upper() == "IFRAME")
                if is_dangerous_url(value, allow_inline_image):
                    del el.attributes[name]
    return unsafe_root


def is_direct_table_child(el: Node, ancestor: Node) -> bool:
    """True if ``el`` belongs to ``ancestor`` and not to a table nested inside it."""
    parent = el.parent_node
    while parent is not None and parent is not ancestor:
        if parent.node_name == "TABLE":
            return False
        parent = parent.parent_node
    return parent is ancestor


def is_node_before(node: Node, other: Node) -> bool:
    """True if ``node`` comes before ``other`` in document order, ancestors first."""
    if node is other:
        return False

    def path(current: Node | None) -> list[Node]:
        out = []
        while current is not None:
            out.append(current)
            current = current.parent_node
        return out[::-1]

    left, right = path(node), path(other)
    if left[0] is not right[0]:
        return False
    depth = 0
    while depth < min(len(left), len(right)) and left[depth] is right[depth]:
        depth += 1
    if depth == len(left):
        return True
    if depth == len(right):
        return False
    sibling = left[depth].next_sibling
    while sibling is not None:
        if sibling is right[depth]:
            return True
        sibling = sibling.next_sibling
    return False


def parse_html(doc: Document | None, html: str) -> DocumentFragment:
    """Parse ``html`` into a fragment, as ``template.innerHTML`` does."""
    return parse_fragment(doc, html)


_PLAIN_CSS_IDENT = js_re(r"/^(?:--|-?[a-zA-Z_])[a-zA-Z0-9_-]*$/")
_UNSELECTABLE_VALUE = js_re(r"/\0|[^\S\t\n\f\r ]/")


def class_or_id_selector(attribute: str, value: str) -> str | None:
    """A selector for a class token or an id, or ``None`` if the value can't round-trip."""
    if not value or _UNSELECTABLE_VALUE.test(value):
        return None
    if _PLAIN_CSS_IDENT.test(value):
        return ("." if attribute == "class" else "#") + value
    escaped = re.sub(r'(["\\])', r"\\\1", value)
    escaped = re.sub(r"[\x01-\x1f\x7f]", lambda m: f"\\{ord(m[0]):x} ", escaped)
    return f'[{attribute}{"~" if attribute == "class" else ""}="{escaped}"]'
