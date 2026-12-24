"""A small DOM with the browser API that upstream Defuddle is written against.

Names are the DOM names in snake case, so upstream code ports line by line. Properties
that return node lists return new lists. Mutating the tree never changes them.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

HTML_NS = "http://www.w3.org/1999/xhtml"
SVG_NS = "http://www.w3.org/2000/svg"
MATHML_NS = "http://www.w3.org/1998/Math/MathML"

ELEMENT_NODE = 1
TEXT_NODE = 3
COMMENT_NODE = 8
DOCUMENT_NODE = 9
DOCUMENT_FRAGMENT_NODE = 11

_VOID = frozenset(
    "area base basefont bgsound br col embed frame hr img input keygen link meta param source track wbr".split()
)
_RAW_TEXT = frozenset("style script xmp iframe noembed noframes plaintext".split())


class Node:
    __slots__ = ("parent_node", "previous_sibling", "next_sibling", "first_child", "last_child", "owner_document")

    node_type = 0
    node_name = ""

    def __init__(self, owner_document: Document | None):
        self.owner_document = owner_document
        self.parent_node: Node | None = None
        self.previous_sibling: Node | None = None
        self.next_sibling: Node | None = None
        self.first_child: Node | None = None
        self.last_child: Node | None = None

    # Reading

    @property
    def child_nodes(self) -> list[Node]:
        out = []
        child = self.first_child
        while child is not None:
            out.append(child)
            child = child.next_sibling
        return out

    @property
    def children(self) -> list[Element]:
        return [c for c in self.child_nodes if isinstance(c, Element)]

    @property
    def child_element_count(self) -> int:
        return len(self.children)

    @property
    def first_element_child(self) -> Element | None:
        child = self.first_child
        while child is not None and not isinstance(child, Element):
            child = child.next_sibling
        return child

    @property
    def last_element_child(self) -> Element | None:
        child = self.last_child
        while child is not None and not isinstance(child, Element):
            child = child.previous_sibling
        return child

    @property
    def next_element_sibling(self) -> Element | None:
        node = self.next_sibling
        while node is not None and not isinstance(node, Element):
            node = node.next_sibling
        return node

    @property
    def previous_element_sibling(self) -> Element | None:
        node = self.previous_sibling
        while node is not None and not isinstance(node, Element):
            node = node.previous_sibling
        return node

    @property
    def parent_element(self) -> Element | None:
        return self.parent_node if isinstance(self.parent_node, Element) else None

    def has_child_nodes(self) -> bool:
        return self.first_child is not None

    def descendants(self) -> Iterator[Node]:
        """Descendant nodes in document order. Do not mutate the tree while iterating."""
        node = self.first_child
        while node is not None:
            yield node
            if node.first_child is not None:
                node = node.first_child
                continue
            while node is not None and node is not self and node.next_sibling is None:
                node = node.parent_node
            if node is None or node is self:
                return
            node = node.next_sibling

    def text_nodes(self) -> list[Text]:
        return [n for n in self.descendants() if isinstance(n, Text)]

    def contains(self, other: Node | None) -> bool:
        """True if ``other`` is this node or a descendant of it."""
        while other is not None:
            if other is self:
                return True
            other = other.parent_node
        return False

    @property
    def text_content(self) -> str:
        return "".join([n.data for n in self.descendants() if isinstance(n, Text)])

    @text_content.setter
    def text_content(self, value: str) -> None:
        self.replace_children()
        if value:
            self.append_child(Text(value, self.owner_document))

    # Changing the tree

    def _unlink(self) -> None:
        parent = self.parent_node
        if parent is None:
            return
        prev, nxt = self.previous_sibling, self.next_sibling
        if prev is None:
            parent.first_child = nxt
        else:
            prev.next_sibling = nxt
        if nxt is None:
            parent.last_child = prev
        else:
            nxt.previous_sibling = prev
        self.parent_node = self.previous_sibling = self.next_sibling = None

    def insert_before(self, node: Node, reference: Node | None) -> Node:
        if node.contains(self):
            raise ValueError("cannot insert a node into its own subtree")
        if reference is not None and reference.parent_node is not self:
            raise ValueError("reference is not a child of this node")
        if isinstance(node, DocumentFragment):
            for child in node.child_nodes:
                self.insert_before(child, reference)
            return node
        if reference is node:
            reference = node.next_sibling
        node._unlink()
        prev = self.last_child if reference is None else reference.previous_sibling
        node.parent_node, node.previous_sibling, node.next_sibling = self, prev, reference
        if prev is None:
            self.first_child = node
        else:
            prev.next_sibling = node
        if reference is None:
            self.last_child = node
        else:
            reference.previous_sibling = node
        return node

    def append_child(self, node: Node) -> Node:
        return self.insert_before(node, None)

    def remove_child(self, node: Node) -> Node:
        if node.parent_node is not self:
            raise ValueError("node is not a child of this node")
        node._unlink()
        return node

    def replace_child(self, new: Node, old: Node) -> Node:
        if new is not old:
            self.insert_before(new, old)
            self.remove_child(old)
        return old

    def _as_node(self, value: Node | str) -> Node:
        return Text(value, self.owner_document) if isinstance(value, str) else value

    def append(self, *nodes: Node | str) -> None:
        for node in nodes:
            self.append_child(self._as_node(node))

    def replace_children(self, *nodes: Node | str) -> None:
        while self.first_child is not None:
            self.first_child._unlink()
        self.append(*nodes)

    def remove(self) -> None:
        self._unlink()

    def before(self, *nodes: Node | str) -> None:
        if self.parent_node is not None:
            for node in nodes:
                self.parent_node.insert_before(self._as_node(node), self)

    def after(self, *nodes: Node | str) -> None:
        if self.parent_node is not None:
            reference = self.next_sibling
            for node in nodes:
                self.parent_node.insert_before(self._as_node(node), reference)

    def replace_with(self, *nodes: Node | str) -> None:
        parent = self.parent_node
        if parent is None:
            return
        marker = Text("", self.owner_document)
        parent.insert_before(marker, self)
        self._unlink()
        marker.before(*nodes)
        marker._unlink()

    def normalize(self) -> None:
        """Merge adjacent text nodes and remove empty ones."""
        for node in self.text_nodes():
            if node.parent_node is None:
                continue
            while isinstance(node.next_sibling, Text):
                node.data += node.next_sibling.data
                node.next_sibling._unlink()
            if not node.data:
                node._unlink()

    def clone_node(self, deep: bool = False) -> Node:
        root = self._clone_shallow()
        if deep:
            stack: list[tuple[Node, Node]] = [(self, root)]
            while stack:
                source, target = stack.pop()
                for child in source.child_nodes:
                    copy = child._clone_shallow()
                    target.append_child(copy)
                    if child.first_child is not None:
                        stack.append((child, copy))
        return root

    def _clone_shallow(self) -> Node:
        raise NotImplementedError

    # Queries

    def query_selector_all(self, selector: str) -> list[Element]:
        from pydefuddle.dom.selectors import compile_selector

        return compile_selector(selector).select(self)

    def query_selector(self, selector: str) -> Element | None:
        from pydefuddle.dom.selectors import compile_selector

        return compile_selector(selector).select_one(self)

    def get_elements_by_tag_name(self, name: str) -> list[Element]:
        name = name.lower()
        return [
            n for n in self.descendants() if isinstance(n, Element) and (name == "*" or n.local_name.lower() == name)
        ]

    # Serialization

    @property
    def inner_html(self) -> str:
        out: list[str] = []
        for child in self.child_nodes:
            _serialize(child, out)
        return "".join(out)


class Text(Node):
    __slots__ = ("data",)

    node_type = TEXT_NODE
    node_name = "#text"

    def __init__(self, data: str, owner_document: Document | None = None):
        super().__init__(owner_document)
        self.data = data

    @property
    def text_content(self) -> str:
        return self.data

    @text_content.setter
    def text_content(self, value: str) -> None:
        self.data = value

    def _clone_shallow(self) -> Text:
        return Text(self.data, self.owner_document)

    def __repr__(self) -> str:
        return f"Text({self.data[:40]!r})"


class Comment(Node):
    __slots__ = ("data",)

    node_type = COMMENT_NODE
    node_name = "#comment"

    def __init__(self, data: str, owner_document: Document | None = None):
        super().__init__(owner_document)
        self.data = data

    @property
    def text_content(self) -> str:
        return self.data

    @text_content.setter
    def text_content(self, value: str) -> None:
        self.data = value

    def _clone_shallow(self) -> Comment:
        return Comment(self.data, self.owner_document)


_ASCII_SPACE = re.compile(r"[\t\n\f\r ]+")


class ClassList:
    __slots__ = ("_el",)

    def __init__(self, el: Element):
        self._el = el

    def __iter__(self) -> Iterator[str]:
        return iter(dict.fromkeys(t for t in _ASCII_SPACE.split(self._el.attributes.get("class", "")) if t))

    def __len__(self) -> int:
        return len(list(iter(self)))

    def contains(self, name: str) -> bool:
        return name in list(self)

    __contains__ = contains

    def add(self, *names: str) -> None:
        self._el.attributes["class"] = " ".join(dict.fromkeys([*self, *names]))

    def remove(self, *names: str) -> None:
        if "class" in self._el.attributes:
            self._el.attributes["class"] = " ".join(t for t in self if t not in names)


class Element(Node):
    __slots__ = ("local_name", "node_name", "namespace_uri", "attributes", "content")

    node_type = ELEMENT_NODE

    def __init__(
        self,
        local_name: str,
        owner_document: Document | None = None,
        namespace_uri: str = HTML_NS,
        attributes: dict[str, str] | None = None,
    ):
        super().__init__(owner_document)
        self.local_name = local_name
        self.namespace_uri = namespace_uri
        # Upper case for HTML, source case for SVG and MathML, as in browsers.
        self.node_name = local_name.upper() if namespace_uri == HTML_NS else local_name
        self.attributes: dict[str, str] = attributes if attributes is not None else {}
        self.content: DocumentFragment | None = None
        if local_name == "template" and namespace_uri == HTML_NS:
            self.content = DocumentFragment(owner_document)

    @property
    def tag_name(self) -> str:
        return self.node_name

    def _attr_key(self, name: str) -> str:
        return name.lower() if self.namespace_uri == HTML_NS else name

    def get_attribute(self, name: str) -> str | None:
        return self.attributes.get(self._attr_key(name))

    def has_attribute(self, name: str) -> bool:
        return self._attr_key(name) in self.attributes

    def set_attribute(self, name: str, value: str) -> None:
        self.attributes[self._attr_key(name)] = value

    def remove_attribute(self, name: str) -> None:
        self.attributes.pop(self._attr_key(name), None)

    @property
    def id(self) -> str:
        return self.attributes.get("id", "")

    @id.setter
    def id(self, value: str) -> None:
        self.attributes["id"] = value

    @property
    def class_name(self) -> str:
        return self.attributes.get("class", "")

    @class_name.setter
    def class_name(self, value: str) -> None:
        self.attributes["class"] = value

    @property
    def class_list(self) -> ClassList:
        return ClassList(self)

    def matches(self, selector: str) -> bool:
        from pydefuddle.dom.selectors import compile_selector

        return compile_selector(selector).matches(self, self)

    def closest(self, selector: str) -> Element | None:
        from pydefuddle.dom.selectors import compile_selector

        compiled = compile_selector(selector)
        node: Node | None = self
        while isinstance(node, Element):
            if compiled.matches(node, self):
                return node
            node = node.parent_node
        return None

    @property
    def inner_html(self) -> str:
        if self.content is not None:
            return self.content.inner_html
        out: list[str] = []
        raw = self.namespace_uri == HTML_NS and self.local_name in _RAW_TEXT
        for child in self.child_nodes:
            _serialize(child, out, raw)
        return "".join(out)

    @inner_html.setter
    def inner_html(self, html: str) -> None:
        from pydefuddle.dom.parser import parse_fragment

        target = self if self.content is None else self.content
        target.replace_children(parse_fragment(self.owner_document, html, self.local_name, self.namespace_uri))

    @property
    def outer_html(self) -> str:
        out: list[str] = []
        _serialize(self, out)
        return "".join(out)

    def _clone_shallow(self) -> Element:
        copy = Element(self.local_name, self.owner_document, self.namespace_uri, dict(self.attributes))
        if self.content is not None:
            copy.content = self.content.clone_node(True)
        return copy

    def __repr__(self) -> str:
        return f"<{self.local_name} {self.attributes}>"


class DocumentFragment(Node):
    __slots__ = ()

    node_type = DOCUMENT_FRAGMENT_NODE
    node_name = "#document-fragment"

    def _clone_shallow(self) -> DocumentFragment:
        return DocumentFragment(self.owner_document)


class Document(Node):
    __slots__ = ("url", "quirks")

    node_type = DOCUMENT_NODE
    node_name = "#document"

    def __init__(self, url: str = ""):
        super().__init__(None)
        self.owner_document = self
        self.url = url
        # True for a page without a doctype, as in jsdom. Its class selectors ignore case.
        self.quirks = False

    @property
    def document_element(self) -> Element | None:
        return self.first_element_child

    @property
    def body(self) -> Element | None:
        root = self.document_element
        return next((c for c in root.children if c.local_name == "body"), None) if root else None

    @property
    def title(self) -> str:
        el = next((e for e in self.get_elements_by_tag_name("title") if e.namespace_uri == HTML_NS), None)
        return _ASCII_SPACE.sub(" ", el.text_content).strip(" ") if el else ""

    def get_element_by_id(self, id_: str) -> Element | None:
        return next((n for n in self.descendants() if isinstance(n, Element) and n.attributes.get("id") == id_), None)

    def create_element(self, name: str) -> Element:
        return Element(name.lower(), self)

    def create_text_node(self, data: str) -> Text:
        return Text(data, self)

    def _clone_shallow(self) -> Document:
        copy = Document(self.url)
        copy.quirks = self.quirks
        return copy

    def clone_node(self, deep: bool = False) -> Document:
        copy = super().clone_node(deep)
        assert isinstance(copy, Document)
        for node in copy.descendants():
            node.owner_document = copy
        return copy


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\xa0", "&nbsp;")


def _escape_attribute(text: str) -> str:
    return text.replace("&", "&amp;").replace('"', "&quot;").replace("\xa0", "&nbsp;")


def _serialize(node: Node, out: list[str], raw: bool = False) -> None:
    # An explicit stack, because real pages nest deeper than the recursion limit.
    stack: list[tuple[Node, bool] | str] = [(node, raw)]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            out.append(item)
            continue
        current, is_raw = item
        if isinstance(current, Text):
            out.append(current.data if is_raw else _escape(current.data))
        elif isinstance(current, Comment):
            out.append(f"<!--{current.data}-->")
        elif isinstance(current, Element):
            name = current.local_name
            attrs = "".join(f' {k}="{_escape_attribute(v)}"' for k, v in current.attributes.items())
            out.append(f"<{name}{attrs}>")
            is_html = current.namespace_uri == HTML_NS
            if is_html and name in _VOID:
                continue
            stack.append(f"</{name}>")
            children = (current.content or current).child_nodes
            child_raw = is_html and name in _RAW_TEXT
            stack.extend((c, child_raw) for c in reversed(children))
        else:
            stack.extend((c, False) for c in reversed(current.child_nodes))
