"""Port of upstream temml's ``src/mathMLTree.js`` and ``src/tree.js``."""

from __future__ import annotations

from typing import Any

from pydefuddle.temml.dom_tree import create_class
from pydefuddle.temml.utils import escape, hyphenate, js_string


class DocumentFragment:
    """Children with no element of their own."""

    def __init__(self, children: list[Any]):
        self.children = children
        self.classes: list[str] = []
        self.style: dict[str, str] = {}
        # A fragment has no type and no attributes; upstream reads both and gets undefined.
        self.type = ""
        self.attributes: dict[str, str] = {}

    def has_class(self, class_name: str) -> bool:
        return class_name in self.classes

    def to_markup(self) -> str:
        return "".join(child.to_markup() for child in self.children)

    def to_text(self) -> str:
        return "".join(child.to_text() for child in self.children)


def new_document_fragment(children: list[Any]) -> DocumentFragment:
    return DocumentFragment(children)


class MathNode:
    """A MathML node of any type, such as ``mo`` or ``mspace``."""

    def __init__(
        self,
        node_type: str,
        children: list[Any] | None = None,
        classes: list[str] | None = None,
        style: dict[str, str] | None = None,
    ):
        self.type = node_type
        self.attributes: dict[str, str] = {}
        self.children = children if children is not None else []
        self.classes = classes if classes is not None else []
        self.style = style if style is not None else {}  # Used for <mstyle> elements
        self.label = ""

    def set_attribute(self, name: str, value: str) -> None:
        self.attributes[name] = value

    def get_attribute(self, name: str) -> str | None:
        return self.attributes.get(name)

    def set_label(self, value: str) -> None:
        self.label = value

    def to_markup(self) -> str:
        markup = "<" + self.type
        for attr, value in self.attributes.items():
            markup += f' {attr}="{escape(value)}"'
        if self.classes:
            markup += f' class="{escape(create_class(self.classes))}"'
        styles = "".join(f"{hyphenate(name)}:{js_string(value)};" for name, value in self.style.items())
        if styles:
            markup += f' style="{styles}"'
        markup += ">"
        markup += "".join(child.to_markup() for child in self._child_list())
        return markup + "</" + self.type + ">"

    def to_text(self) -> str:
        return "".join(child.to_text() for child in self._child_list())

    def _child_list(self) -> list[Any]:
        """Upstream sometimes passes a single node as the children; it then has no length."""
        return self.children if isinstance(self.children, list) else []


class TextNode:
    """A piece of text."""

    def __init__(self, text: str):
        self.text = text
        self.type = ""
        self.attributes: dict[str, str] = {}

    def to_markup(self) -> str:
        return escape(self.to_text())

    def to_text(self) -> str:
        return self.text


def wrap_with_mstyle(expression: list[Any]) -> MathNode:
    """An ``<mstyle>`` acts as its own implicit ``<mrow>``, so never nest the two."""
    if len(expression) == 1 and expression[0].type == "mrow":
        node = expression.pop()
        node.type = "mstyle"
        return node
    return MathNode("mstyle", expression)
