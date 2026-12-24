"""Build the DOM from HTML with justhtml, a spec-compliant HTML5 parser."""

from __future__ import annotations

from typing import Any

from justhtml import JustHTML
from justhtml.parser.context import FragmentContext

from pydefuddle.dom.nodes import HTML_NS, MATHML_NS, SVG_NS, Comment, Document, DocumentFragment, Element, Node, Text

_NAMESPACES = {"svg": SVG_NS, "math": MATHML_NS}
_SHORT_NAMESPACES = {SVG_NS: "svg", MATHML_NS: "math"}


def _copy_children(source: Any, target: Node, document: Document) -> None:
    stack = [(source, target)]
    while stack:
        src, dst = stack.pop()
        for child in src.children or []:
            name = child.name
            if name == "#text":
                dst.append_child(Text(child.data or "", document))
            elif name == "#comment":
                dst.append_child(Comment(child.data or "", document))
            elif not name.startswith(("#", "!")):
                attrs = {k: v or "" for k, v in (child.attrs or {}).items()}
                element = Element(name, document, _NAMESPACES.get(child.namespace, HTML_NS), attrs)
                dst.append_child(element)
                content = getattr(child, "template_content", None)
                if content is not None and element.content is not None:
                    stack.append((content, element.content))
                if child.children:
                    stack.append((child, element))


def parse_document(html: str, url: str = "") -> Document:
    document = Document(url)
    root = JustHTML(html, sanitize=False, scripting_enabled=False).root
    document.quirks = all(child.name != "!doctype" for child in root.children)
    _copy_children(root, document, document)
    return document


def parse_fragment(
    document: Document | None, html: str, context: str = "template", namespace: str = HTML_NS
) -> DocumentFragment:
    """Parse ``html`` as the ``innerHTML`` of a ``context`` element."""
    document = document or Document()
    fragment = DocumentFragment(document)
    if html:
        parsed = JustHTML(
            html,
            sanitize=False,
            scripting_enabled=False,
            fragment_context=FragmentContext(context, _SHORT_NAMESPACES.get(namespace)),
        )
        _copy_children(parsed.root, fragment, document)
    return fragment
