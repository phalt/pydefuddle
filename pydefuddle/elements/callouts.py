"""Port of upstream ``src/elements/callouts.ts``."""

from pydefuddle._js import js_re, trim
from pydefuddle.dom import Document, Element
from pydefuddle.utils.dom import transfer_content

_DISPLAY_NONE = js_re(r"/display\s*:\s*none\s*;?/gi")
_ADMONITION_TYPES = frozenset(
    "info warning note tip danger caution important abstract success question failure bug example quote".split()
)


def _create_callout(doc: Document, type_: str, title: str, content_source: Element) -> Element:
    callout = doc.create_element("div")
    callout.set_attribute("data-callout", type_)
    callout.class_name = "callout"

    title_div = doc.create_element("div")
    title_div.class_name = "callout-title"
    title_inner = doc.create_element("div")
    title_inner.class_name = "callout-title-inner"
    title_inner.text_content = title
    title_div.append_child(title_inner)
    callout.append_child(title_div)

    content_div = doc.create_element("div")
    content_div.class_name = "callout-content"
    transfer_content(content_source, content_div)
    callout.append_child(content_div)
    return callout


def _capitalize(text: str) -> str:
    return text[:1].upper() + text[1:]


def _type_from_class(el: Element, prefix: str, ignored: str = "") -> str:
    """The type in a class such as ``alert-warning``. The type is empty if the class is only the prefix."""
    name = next((c for c in el.class_list if c.startswith(prefix) and c != ignored), None)
    return "note" if name is None else name.removeprefix(prefix)


def _take_title(title_el: Element | None, type_: str) -> str:
    """Remove the title element and return its text, or the capitalized type if it has none."""
    if title_el is None:
        return _capitalize(type_)
    title_el.remove()
    return trim(title_el.text_content) or _capitalize(type_)


def standardize_callouts(element: Element) -> None:
    """Give callouts from different sources one structure.

    Runs before selector removal, so that ``.alert`` and similar classes are not stripped.
    """
    doc = element.owner_document
    if doc is None:
        return

    # Obsidian callouts already have the right structure. Expand the collapsed ones, so that
    # the removal of hidden elements keeps their content.
    for el in element.query_selector_all(".callout.is-collapsed, .callout.is-collapsible"):
        is_collapsed = el.class_list.contains("is-collapsed")
        el.class_list.remove("is-collapsed", "is-collapsible")
        if not el.has_attribute("data-callout-fold"):
            el.set_attribute("data-callout-fold", "-" if is_collapsed else "+")

        fold = el.query_selector(".callout-fold")
        if fold is not None:
            fold.remove()

        content = el.query_selector(".callout-content")
        style = content.get_attribute("style") if content is not None else None
        if content is not None and style:
            cleaned = trim(_DISPLAY_NONE.replace(style, ""))
            if cleaned:
                content.set_attribute("style", cleaned)
            else:
                content.remove_attribute("style")

    # GitHub Markdown alerts
    for el in element.query_selector_all(".markdown-alert"):
        type_ = _type_from_class(el, "markdown-alert-")
        title_el = el.query_selector(".markdown-alert-title")
        if title_el is not None:
            title_el.remove()
        el.replace_with(_create_callout(doc, type_, _capitalize(type_), el))

    for el in element.query_selector_all('aside[class*="callout"]'):
        type_ = _type_from_class(el, "callout-")
        content = el.query_selector(".callout-content")
        el.replace_with(_create_callout(doc, type_, _capitalize(type_), content or el))

    # Hugo and Docsy admonitions
    for el in element.query_selector_all(".admonition"):
        if el.get_attribute("data-callout"):
            continue
        type_ = next((c for c in el.class_list if c in _ADMONITION_TYPES), "note")
        title = _take_title(el.query_selector(".admonition-title"), type_)
        content = el.query_selector(".admonition-content") or el.query_selector(".details-content") or el
        el.replace_with(_create_callout(doc, type_, title, content))

    # Bootstrap alerts
    for el in element.query_selector_all('.alert[class*="alert-"]'):
        type_ = _type_from_class(el, "alert-", ignored="alert-dismissible")
        title = _take_title(el.query_selector(".alert-heading, .alert-title"), type_)
        el.replace_with(_create_callout(doc, type_, title, el))
