"""Port of upstream temml's ``src/domTree.js``, the HTML nodes it builds for an error."""

from typing import Any

from pydefuddle.temml.utils import escape, hyphenate, js_string


def create_class(classes: list[str]) -> str:
    return " ".join(cls for cls in classes if cls)


def _markup(node: Any, tag_name: str) -> str:
    markup = f"<{tag_name}"
    if node.classes:
        markup += f' class="{escape(create_class(node.classes))}"'
    styles = "".join(f"{hyphenate(name)}:{js_string(value)};" for name, value in node.style.items())
    if styles:
        markup += f' style="{styles}"'
    for attr, value in node.attributes.items():
        markup += f' {attr}="{escape(value)}"'
    markup += ">"
    markup += "".join(child.to_markup() for child in node.children)
    return markup + f"</{tag_name}>"


class Span:
    """A span node, with classes, children and an inline style."""

    def __init__(self, classes: list[str] | None = None, children: list[Any] | None = None, style: dict | None = None):
        self.classes = classes or []
        self.attributes: dict[str, str] = {}
        self.style = style or {}
        self.children = children or []

    def set_attribute(self, attribute: str, value: str) -> None:
        self.attributes[attribute] = value

    def to_markup(self) -> str:
        return _markup(self, "span")


class TextNode:
    """A piece of text."""

    def __init__(self, text: str):
        self.text = text

    def to_markup(self) -> str:
        return escape(self.text)


class AnchorNode:
    """An ``<a href="…">`` node."""

    def __init__(self, href: str, classes: list[str], children: list[Any] | None = None):
        self.href = href
        self.classes = classes
        self.children = children or []
        # An anchor has no type, attributes or style; upstream reads them and gets undefined.
        self.type = ""
        self.attributes: dict[str, str] = {}
        self.style: dict[str, Any] = {}

    def to_markup(self) -> str:
        markup = f"<a href='{escape(self.href)}'"
        if self.classes:
            markup += f' class="{escape(create_class(self.classes))}"'
        markup += ">"
        markup += "".join(child.to_markup() for child in self.children)
        return markup + "</a>"


class Img:
    """An image embed."""

    def __init__(self, src: str, alt: str, style: dict):
        self.alt = alt
        self.src = src
        self.classes = ["mord"]
        self.style = style

    def has_class(self, class_name: str) -> bool:
        return class_name in self.classes

    def to_markup(self) -> str:
        markup = f"<img src='{self.src}' alt='{self.alt}'"
        styles = "".join(f"{hyphenate(name)}:{js_string(value)};" for name, value in self.style.items())
        if styles:
            markup += f' style="{escape(styles)}"'
        return markup + ">"
