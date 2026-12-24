"""Port of upstream ``src/elements/headings.ts``."""

from pydefuddle._js import WHITESPACE, js_re, trim
from pydefuddle.constants import ALLOWED_ATTRIBUTES
from pydefuddle.dom import Document, Element, Node, Text
from pydefuddle.elements._rule import ElementRule

# Footnote references produced by standardize_footnotes
_FOOTNOTE_REF_MARKER = 'sup[id^="fnref:"]'
_FOOTNOTE_REF = f'{_FOOTNOTE_REF_MARKER} > a[href^="#fn:"]'

# Upstream's class also lists a link emoji and U+FEFF, but neither can match there: the emoji is
# two UTF-16 units and the regex has no "u" flag, and trim() removes U+FEFF.
_PERMALINK_SYMBOL = js_re(r"/^[#¶§]$/")


def remove_permalink_anchors(element: Element) -> None:
    """Remove permalink anchors from headings, and anchors with a permalink class."""
    for link in element.query_selector_all(
        "h1 a, h2 a, h3 a, h4 a, h5 a, h6 a, a.permalink, a.anchor-link, a.heading-anchor"
    ):
        if is_permalink_anchor(link):
            link.remove()


def is_permalink_anchor(node: Element) -> bool:
    if node.tag_name.lower() != "a" or node.matches(_FOOTNOTE_REF):
        return False
    if (node.get_attribute("href") or "").startswith("#"):
        return True
    if "permalink" in (node.get_attribute("title") or "").lower():
        return True
    class_name = (node.get_attribute("class") or "").lower()
    if any(name in class_name for name in ("permalink", "heading-anchor", "anchor-link")):
        return True
    return _PERMALINK_SYMBOL.test(trim(node.text_content))


def _append_heading_content(source: Node, target: Element) -> None:
    """Move the text of ``source``, and its math and footnote references, to ``target``."""
    stack = source.child_nodes[::-1]
    while stack:
        node = stack.pop()
        if isinstance(node, Text):
            target.append_child(node)
        elif isinstance(node, Element):
            if node.matches("math") or node.matches(_FOOTNOTE_REF_MARKER):
                target.append_child(node)
            else:
                stack.extend(node.child_nodes[::-1])


def _is_heading_nav_element(node: Element) -> bool:
    tag = node.tag_name.lower()
    if tag == "button" or (tag == "a" and is_permalink_anchor(node)):
        return True
    if node.class_list.contains("anchor") or node.class_list.contains("permalink-widget"):
        return True
    return tag in ("span", "div") and any(is_permalink_anchor(a) for a in node.query_selector_all("a"))


def _simplify_heading(el: Element, doc: Document) -> Element:
    heading = doc.create_element(el.tag_name)
    for name, value in el.attributes.items():
        if name in ALLOWED_ATTRIBUTES:
            heading.set_attribute(name, value)

    if el.first_element_child is None:
        heading.text_content = trim(el.text_content)
        return heading

    clone = el.clone_node(True)
    nav_elements = [n for n in clone.query_selector_all("*") if _is_heading_nav_element(n)]
    # Keep the first navigation element in case it holds the whole title
    fallback = nav_elements[0].clone_node(True) if nav_elements else None
    if fallback is not None:
        # A wrapper holding the whole title can also hold its permalink
        stripped = fallback.clone_node(True)
        for a in stripped.query_selector_all("a"):
            if is_permalink_anchor(a):
                a.remove()
        if trim(stripped.text_content):
            fallback.replace_children(*stripped.child_nodes)
    for nav_element in nav_elements:
        nav_element.remove()

    source = fallback if fallback is not None and not trim(clone.text_content) else clone
    _append_heading_content(source, heading)
    first, last = heading.first_child, heading.last_child
    if isinstance(first, Text):
        first.data = first.data.lstrip(WHITESPACE)
    if isinstance(last, Text):
        last.data = last.data.rstrip(WHITESPACE)
    return heading


heading_rules = [ElementRule(selector="h1, h2, h3, h4, h5, h6", element="keep", transform=_simplify_heading)]
