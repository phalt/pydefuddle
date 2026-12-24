"""CSS selectors for the DOM. Covers the syntax that upstream Defuddle uses."""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import lru_cache

from pydefuddle.dom.nodes import HTML_NS, Element, Node

Test = Callable[[Element, Node], bool]

_IDENT = re.compile(r"(?:\\[0-9a-fA-F]{1,6}[ \t\n\r\f]?|\\[^0-9a-fA-F\n]|[A-Za-z0-9_-]|[^\x00-\x7f])+")
_ESCAPE = re.compile(r"\\(?:([0-9a-fA-F]{1,6})[ \t\n\r\f]?|(.))", re.S)
_WS = re.compile(r"[ \t\n\r\f]*")
_ASCII_SPACE = re.compile(r"[ \t\n\r\f]+")
_NTH = re.compile(r"^(?:([+-]?\d*)n\s*([+-]\s*\d+)?|([+-]?\d+))$")
_COMBINATORS = ">+~"
# HTML compares the values of these attributes without case.
_CASELESS_ATTRIBUTES = frozenset(
    """accept accept-charset align alink axis bgcolor charset checked clear codetype color compact declare defer dir
    direction disabled enctype face frame hreflang http-equiv lang language link media method multiple nohref noresize
    noshade nowrap readonly rel rev rules scope scrolling selected shape target text type valign valuetype
    vlink""".split()
)


class SelectorError(ValueError):
    """The selector is invalid, where a browser throws a ``SyntaxError``."""


def _unescape(text: str) -> str:
    return _ESCAPE.sub(lambda m: chr(int(m[1], 16)) if m[1] else m[2], text)


class _Compound:
    __slots__ = ("tests", "key")

    def __init__(self) -> None:
        self.tests: list[Test] = []
        # The most selective required feature: an id, class, tag or attribute name.
        self.key: tuple[int, str] | None = None

    def add(self, test: Test, key: tuple[int, str] | None = None) -> None:
        self.tests.append(test)
        if key and (self.key is None or key[0] < self.key[0]):
            self.key = key

    def matches(self, el: Element, scope: Node) -> bool:
        return all(test(el, scope) for test in self.tests)


# A complex selector, right to left: the subject, then (combinator, compound) pairs.
_Complex = tuple[_Compound, list[tuple[str, _Compound]]]


def _matches_complex(complex_: _Complex, el: Element, scope: Node) -> bool:
    subject, rest = complex_
    return subject.matches(el, scope) and _matches_rest(rest, 0, el, scope)


def _matches_rest(rest: list[tuple[str, _Compound]], i: int, el: Element, scope: Node) -> bool:
    if i == len(rest):
        return True
    combinator, compound = rest[i]
    if combinator in " >":
        node = el.parent_node
        while isinstance(node, Element):
            if compound.matches(node, scope) and _matches_rest(rest, i + 1, node, scope):
                return True
            if combinator == ">":
                return False
            node = node.parent_node
        return False
    sibling = el.previous_element_sibling
    while sibling is not None:
        if compound.matches(sibling, scope) and _matches_rest(rest, i + 1, sibling, scope):
            return True
        if combinator == "+":
            return False
        sibling = sibling.previous_element_sibling
    return False


class Selector:
    def __init__(self, complexes: list[_Complex]):
        self._complexes = complexes
        self._by_key: dict[tuple[int, str], list[_Complex]] = {}
        self._unkeyed: list[_Complex] = []
        for complex_ in complexes:
            key = complex_[0].key
            if key is None:
                self._unkeyed.append(complex_)
            else:
                self._by_key.setdefault(key, []).append(complex_)

    def matches(self, el: Element, scope: Node) -> bool:
        if len(self._complexes) == 1:
            return _matches_complex(self._complexes[0], el, scope)
        for complex_ in self._unkeyed:
            if _matches_complex(complex_, el, scope):
                return True
        by_key = self._by_key
        keys = [(2, el.local_name.lower()), *((3, name) for name in el.attributes)]
        if "id" in el.attributes:
            keys.append((0, el.attributes["id"]))
        if "class" in el.attributes:
            keys.extend((1, name.lower()) for name in el.class_list)
        return any(_matches_complex(c, el, scope) for key in keys if key in by_key for c in by_key[key])

    def select(self, root: Node) -> list[Element]:
        return [n for n in root.descendants() if isinstance(n, Element) and self.matches(n, root)]

    def select_one(self, root: Node) -> Element | None:
        return next((n for n in root.descendants() if isinstance(n, Element) and self.matches(n, root)), None)


class _Parser:
    def __init__(self, source: str):
        self.s = source
        self.i = 0

    def error(self) -> SelectorError:
        return SelectorError(f"invalid selector at {self.i}: {self.s!r}")

    def skip(self) -> bool:
        m = _WS.match(self.s, self.i)
        assert m is not None
        moved = m.end() > self.i
        self.i = m.end()
        return moved

    def peek(self) -> str:
        return self.s[self.i : self.i + 1]

    def take(self, text: str) -> None:
        if not self.s.startswith(text, self.i):
            raise self.error()
        self.i += len(text)

    def ident(self) -> str:
        m = _IDENT.match(self.s, self.i)
        if not m:
            raise self.error()
        self.i = m.end()
        return _unescape(m[0])

    def selector_list(self, until: str = "") -> Selector:
        complexes = [self.complex()[1]]
        while self.peek() == ",":
            self.i += 1
            complexes.append(self.complex()[1])
        if self.peek() != until:
            raise self.error()
        return Selector(complexes)

    def complex(self, relative: bool = False) -> tuple[str, _Complex]:
        self.skip()
        lead = " "
        if relative and self.peek() and self.peek() in _COMBINATORS:
            lead = self.peek()
            self.i += 1
            self.skip()
        parts: list[tuple[str, _Compound]] = [("", self.compound())]
        while True:
            spaced = self.skip()
            ch = self.peek()
            if ch in ("", ",", ")"):
                break
            if ch in _COMBINATORS:
                self.i += 1
                self.skip()
                parts.append((ch, self.compound()))
            elif spaced:
                parts.append((" ", self.compound()))
            else:
                raise self.error()
        rest = [(parts[n][0], parts[n - 1][1]) for n in range(len(parts) - 1, 0, -1)]
        return lead, (parts[-1][1], rest)

    def compound(self) -> _Compound:
        out = _Compound()
        start = self.i
        if self.peek() == "*":
            self.i += 1
            out.add(lambda el, scope: True)
        elif _IDENT.match(self.s, self.i):
            self._tag(out, self.ident())
        while True:
            ch = self.peek()
            if ch == "#":
                self.i += 1
                self._id(out, self.ident())
            elif ch == ".":
                self.i += 1
                self._class(out, self.ident())
            elif ch == "[":
                self._attribute(out)
            elif ch == ":":
                self._pseudo(out)
            else:
                break
        if self.i == start:
            raise self.error()
        return out

    @staticmethod
    def _tag(out: _Compound, name: str) -> None:
        lower = name.lower()
        out.add(
            lambda el, scope: el.local_name == (lower if el.namespace_uri == HTML_NS else name),
            (2, lower),
        )

    @staticmethod
    def _id(out: _Compound, value: str) -> None:
        out.add(lambda el, scope: el.attributes.get("id") == value, (0, value))

    @staticmethod
    def _class(out: _Compound, value: str) -> None:
        lower = value.lower()

        def test(el: Element, scope: Node) -> bool:
            names = el.attributes.get("class")
            if not names:
                return False
            if value in names and value in el.class_list:
                return True
            return el.owner_document.quirks and lower in names.lower() and lower in _ASCII_SPACE.split(names.lower())

        out.add(test, (1, lower))

    def _attribute(self, out: _Compound) -> None:
        self.take("[")
        self.skip()
        name = self.ident()
        if self.peek() == ":":  # linkedom and browsers differ here. Upstream escapes it.
            raise self.error()
        self.skip()
        op = ""
        value = ""
        fold = name.lower() in _CASELESS_ATTRIBUTES
        if self.peek() != "]":
            if self.peek() in ("~", "|", "^", "$", "*"):
                op = self.peek()
                self.i += 1
            self.take("=")
            op += "="
            self.skip()
            quote = self.peek()
            if quote in ("'", '"'):
                m = re.compile(rf"{quote}((?:\\.|[^\\{quote}])*){quote}", re.S).match(self.s, self.i)
                if not m:
                    raise self.error()
                self.i = m.end()
                value = _unescape(m[1])
            else:
                value = self.ident()
            self.skip()
            if self.peek() in ("i", "I", "s", "S"):
                fold = fold or self.peek() in "iI"
                self.i += 1
                self.skip()
        self.take("]")
        if fold:
            value = value.lower()

        def test(el: Element, scope: Node) -> bool:
            actual = el.attributes.get(name)
            if actual is None:
                actual = el.attributes.get(name.lower())
                if actual is None:
                    return False
            if fold:
                actual = actual.lower()
            if op == "":
                return True
            if op == "=":
                return actual == value
            if not value:
                return False
            if op == "*=":
                return value in actual
            if op == "^=":
                return actual.startswith(value)
            if op == "$=":
                return actual.endswith(value)
            if op == "~=":
                return value in _ASCII_SPACE.split(actual)
            return actual == value or actual.startswith(value + "-")

        out.add(test, (3, name) if name == name.lower() else None)

    def _argument(self) -> str:
        self.take("(")
        end = self.s.index(")", self.i)
        value = self.s[self.i : end].strip()
        self.i = end + 1
        return value

    def _pseudo(self, out: _Compound) -> None:
        self.take(":")
        name = self.ident().lower()
        if name in ("not", "is", "where", "matches"):
            self.take("(")
            inner = self.selector_list(")")
            self.take(")")
            if name == "not":
                out.add(lambda el, scope: not inner.matches(el, scope))
            else:
                out.add(inner.matches)
        elif name == "has":
            self.take("(")
            relatives = [self.complex(relative=True)]
            while self.peek() == ",":
                self.i += 1
                relatives.append(self.complex(relative=True))
            self.take(")")
            out.add(lambda el, scope: any(_has(el, lead, complex_) for lead, complex_ in relatives))
        elif name == "scope":
            out.add(lambda el, scope: el is scope)
        elif name == "root":
            out.add(lambda el, scope: el.parent_element is None)
        elif name == "empty":
            out.add(lambda el, scope: all(c.node_type == 8 for c in el.child_nodes))
        elif name == "first-child":
            out.add(lambda el, scope: el.previous_element_sibling is None)
        elif name == "last-child":
            out.add(lambda el, scope: el.next_element_sibling is None)
        elif name == "only-child":
            out.add(lambda el, scope: el.previous_element_sibling is None and el.next_element_sibling is None)
        elif name == "first-of-type":
            out.add(lambda el, scope: _type_index(el, False) == 1)
        elif name == "last-of-type":
            out.add(lambda el, scope: _type_index(el, True) == 1)
        elif name in ("nth-child", "nth-last-child", "nth-of-type"):
            step, offset = _parse_nth(self._argument(), self)

            def nth(el: Element, scope: Node) -> bool:
                if name == "nth-of-type":
                    index = _type_index(el, False)
                else:
                    siblings = el.parent_node.children if el.parent_node else [el]
                    index = siblings.index(el) + 1
                    if name == "nth-last-child":
                        index = len(siblings) - index + 1
                delta = index - offset
                return delta == 0 if step == 0 else delta % step == 0 and delta // step >= 0

            out.add(nth)
        elif name == "checked":
            out.add(lambda el, scope: "checked" in el.attributes)
        else:
            raise SelectorError(f"unsupported pseudo-class :{name} in {self.s!r}")


def _parse_nth(text: str, parser: _Parser) -> tuple[int, int]:
    text = {"odd": "2n+1", "even": "2n"}.get(text.lower(), text.lower())
    m = _NTH.match(text)
    if not m:
        raise parser.error()
    if m[3]:
        return 0, int(m[3])
    step = {"": 1, "+": 1, "-": -1}.get(m[1])
    return (int(m[1]) if step is None else step), int((m[2] or "0").replace(" ", ""))


def _type_index(el: Element, from_end: bool) -> int:
    count = 1
    node = el.next_element_sibling if from_end else el.previous_element_sibling
    while node is not None:
        if node.local_name == el.local_name:
            count += 1
        node = node.next_element_sibling if from_end else node.previous_element_sibling
    return count


def _has(el: Element, lead: str, complex_: _Complex) -> bool:
    anchor = _Compound()
    anchor.add(lambda candidate, scope: candidate is el)
    anchored: _Complex = (complex_[0], [*complex_[1], (lead, anchor)])
    if lead in " >":
        candidates = (n for n in el.descendants() if isinstance(n, Element))
    else:
        parent = el.parent_node
        candidates = (n for n in parent.descendants() if isinstance(n, Element)) if parent else iter(())
    return any(_matches_complex(anchored, c, el) for c in candidates)


@lru_cache(maxsize=2048)
def compile_selector(selector: str) -> Selector:
    return _Parser(selector).selector_list()
