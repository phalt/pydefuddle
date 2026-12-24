"""Convert MathML to LaTeX exactly as the npm package mathml-to-latex 1.8.0 does.

The package parses its input with @xmldom/xmldom, which recovers from some malformed
input and gives up on the rest. That behaviour reaches the output, so ``_XmlParser`` is
a port of xmldom's SAX loop, not a general XML parser. The error messages are kept
because the package reads them to decide how to repair the input.

The tables come from ``scripts/sync_mathml_tables.mjs``.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

from pydefuddle._js import js_re, parse_float, trim

_TABLES = json.loads((Path(__file__).parent / "data" / "mathml_tables.json").read_text(encoding="utf-8"))
_GRAMMAR = _TABLES["xmlGrammar"]


class MathMLConversionError(ValueError):
    """Raised where ``MathMLToLaTeX.convert`` throws."""


class MathNode:
    __slots__ = ("name", "value", "children", "attributes", "latex")

    def __init__(self, name: str, value: str, children: list[MathNode], attributes: dict[str, str]):
        self.name = name
        self.value = value
        self.children = children
        self.attributes = attributes
        self.latex = ""


def convert(mathml: str) -> str:
    """Return the LaTeX for every ``<math>`` element in ``mathml``."""
    return _join_surrogates(trim("".join(_tree_to_latex(root) for root in _parse_math_elements(mathml))))


def _join_surrogates(text: str) -> str:
    """Pair up surrogates that came from separate character references, as UTF-16 strings do."""
    if not re.search("[\ud800-\udfff]", text):
        return text
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "surrogatepass")


# XML parsing

_XML_ENTITIES = {"amp": "&", "apos": "'", "gt": ">", "lt": "<", "quot": '"'}
_XML_NS = "http://www.w3.org/XML/1998/namespace"
_XMLNS_NS = "http://www.w3.org/2000/xmlns/"
_XML_SPACE = " \t\r\n"

_ENTITY = js_re(r"/&#?\w+;?/g")
_REFERENCE = js_re(_GRAMMAR["Reference"], "")
_QNAME_EXACT = js_re(f"^{_GRAMMAR['QName']}$", "")
_QNAME_START = js_re(f"^({_GRAMMAR['QName']})", "")
_END_TAG_NAME = js_re(rf"^({_GRAMMAR['QName']})[\x20\x09\x0D\x0A]*$", "")
_END_TAG_NAME_MULTILINE = js_re(_END_TAG_NAME.source, "m")
_PI = js_re(_GRAMMAR["PI"], "")
_XML_DECL = js_re(_GRAMMAR["XMLDecl"], "")
_EXTERNAL_ID = js_re(_GRAMMAR["ExternalID_match"], "")


class _FatalError(Exception):
    """xmldom's ``ParseError``. No document is returned."""


class _RecoverableError(Exception):
    """An error that the SAX loop catches. It then treats the ``<`` as text."""


class _XmlNode:
    __slots__ = ("tag", "parent", "attributes", "children", "text", "has_non_text")

    def __init__(self, tag: str | None, parent: _XmlNode | None):
        self.tag = tag
        self.parent = parent
        self.attributes: dict[tuple[str | None, str], tuple[str, str]] = {}
        self.children: list[_XmlNode] = []
        self.text: list[str] = []
        self.has_non_text = False


class _StartTag:
    __slots__ = ("name", "attributes", "closed")

    def __init__(self) -> None:
        self.name = ""
        self.attributes: dict[str, str] = {}
        self.closed = False

    def set_name(self, name: str) -> None:
        if not _QNAME_EXACT.test(name):
            raise _RecoverableError(f"invalid tagName:{name}")
        self.name = name


class _XmlParser:
    def __init__(self, source: str, on_error: Callable[[str], None]):
        self.source = js_re(r"/[\r\u0085\u2028\u2029]/g").replace(js_re(r"/\r[\n\u0085]/g").replace(source, "\n"), "\n")
        self.on_error = on_error
        self.document = _XmlNode(None, None)
        self.root: _XmlNode | None = None
        self.has_doctype = False
        self.current: _XmlNode | None = None
        self.unclosed: list[str] = []
        self.namespaces: list[dict[str, str]] = [{"xml": _XML_NS}]

    def report(self, message: str) -> None:
        try:
            self.on_error(message)
        except (re.error, ValueError) as error:
            raise _FatalError(message) from error

    def fatal(self, message: str) -> _FatalError:
        self.report(message)
        return _FatalError(message)

    def parse(self) -> _XmlNode:
        source = self.source
        start = 0
        while True:
            tag_start = source.find("<", start)
            if tag_start < 0:
                self._finish(source[start:])
                break
            if tag_start > start:
                text = source[start:tag_start]
                if not self.unclosed:
                    outside = js_re(r"/[\x20\x09\x0D\x0A]*/g").replace(text, "")
                    if outside:
                        self.report(f"Unexpected content outside root element: '{outside}'")
                self._characters(text)
                start = tag_start
            try:
                following = source[tag_start + 1 : tag_start + 2]
                if following == "/":
                    end = self._end_tag(tag_start)
                    if end is None:
                        break
                elif following == "?":
                    end = self._processing_instruction(tag_start)
                elif following == "!":
                    end = self._declaration(tag_start)
                else:
                    end = self._start_tag(tag_start)
            except _RecoverableError as error:
                self.report(f"element parse error: Error: {error}")
                end = -1
            if end > start:
                start = end
            else:
                self._characters("<")
                start += 1
        if self.root is None:
            raise self.fatal("missing root element")
        return self.document

    def _finish(self, rest: str) -> None:
        if self.unclosed:
            raise self.fatal("unclosed xml tag(s): " + ", ".join(self.unclosed))
        if self.root is not None and trim(rest):
            self.report("Extra content at the end of the document")

    def _characters(self, raw: str) -> None:
        text = _ENTITY.replace(raw, self._entity)
        if self.current is not None:
            self.current.text.append(text)

    def _entity(self, match: re.Match[str]) -> str:
        reference = match.group(0)
        if not reference.endswith(";"):
            self.report("EntityRef: expecting ;")
            return reference
        if not _REFERENCE.py.fullmatch(reference):
            self.report(f"entity not matching Reference production: {reference}")
            return reference
        key = reference[1:-1]
        if key in _XML_ENTITIES:
            return _XML_ENTITIES[key]
        if key[0] == "#":
            return _from_char_code(key[1:])
        self.report(f"entity not found:{reference}")
        return reference

    def _append(self, node: _XmlNode) -> None:
        parent = self.current or self.document
        if parent is self.document and node.tag is not None:
            if self.root is not None:
                raise self._dom_error("Only one element can be added and only after doctype")
            self.root = node
        node.parent = parent
        parent.has_non_text = True
        parent.children.append(node)

    def _dom_error(self, message: str) -> _FatalError:
        return self.fatal(f"Error constructing the DOM: {message}")

    def _check_name(self, namespace: str | None, name: str) -> tuple[str | None, str]:
        namespace = namespace or None
        prefix, colon, local = name.partition(":")
        if not colon:
            prefix, local = "", name
        if prefix and namespace is None:
            raise self._dom_error("prefix is non-null and namespace is null")
        if prefix == "xml" and namespace != _XML_NS:
            raise self._dom_error('prefix is "xml" and namespace is not the XML namespace')
        if ("xmlns" in (prefix, name)) != (namespace == _XMLNS_NS):
            raise self._dom_error("xmlns and the XMLNS namespace must be used together")
        return namespace, local

    def _end_tag(self, tag_start: int) -> int | None:
        """Return the end index, or ``None`` when parsing stops without an error."""
        end = self.source.find(">", tag_start + 2)
        raw = self.source[tag_start + 2 : end if end > 0 else None]
        if not raw:
            raise self.fatal("end tag name missing")
        name = _END_TAG_NAME.match(raw) if end > 0 else None
        if name is None:
            name = _QNAME_START.match(raw) if end > 0 else None
            if name is None or not _END_TAG_NAME_MULTILINE.test(raw):
                raise self.fatal(f'end tag name contains invalid characters: "{raw}"')
            self.report(f'end tag name is followed by a line break and trailing content: "{raw}"')
        if self.root is None:
            return None
        if not self.unclosed and self.current is None:
            raise _RecoverableError("end tag after the document was closed")
        current_name = self.unclosed[-1] if self.unclosed else self.root.tag
        if current_name != name.group(1):
            raise self.fatal(f'Opening and ending tag mismatch: "{current_name}" != "{raw}"')
        self.namespaces.pop()
        if self.unclosed:
            self.unclosed.pop()
        self.current = self.current.parent if self.current else None
        return end + 1

    def _start_tag(self, tag_start: int) -> int:
        if not self.namespaces:
            raise _RecoverableError("start tag after the document was closed")
        tag = _StartTag()
        end = self._scan_start_tag(tag_start + 1, tag)
        if not tag.closed:
            self.unclosed.append(tag.name)

        namespaces = self.namespaces[-1]
        declared = {
            name[6:]: value for name, value in tag.attributes.items() if name == "xmlns" or name.startswith("xmlns:")
        }
        if declared:
            namespaces = {**namespaces, **declared}

        prefix = tag.name.partition(":")[0] if ":" in tag.name else ""
        self._check_name(namespaces.get(prefix), tag.name)
        node = _XmlNode(tag.name, None)
        self._append(node)
        for name, value in tag.attributes.items():
            attr_prefix = name.partition(":")[0] if ":" in name else ""
            if "xmlns" in (name, attr_prefix):
                namespace = _XMLNS_NS
            else:
                namespace = namespaces.get(attr_prefix) if attr_prefix else None
            node.attributes[self._check_name(namespace, name)] = (name, value)
        if tag.closed:
            self.current = node.parent
        else:
            self.current = node
            self.namespaces.append(namespaces)
        return end + 1

    def _add_attribute(self, tag: _StartTag, name: str, value: str) -> None:
        if name in tag.attributes:
            raise self.fatal(f"Attribute {name} redefined")
        if "<" in value:
            raise self.fatal("Unescaped '<' not allowed in attributes values")
        value = _ENTITY.replace(js_re(r"/[\t\n\r]/g").replace(value, " "), self._entity)
        if not _QNAME_EXACT.test(name):
            raise _RecoverableError(f"invalid attribute:{name}")
        tag.attributes[name] = _join_surrogates(value)

    def _scan_start_tag(self, start: int, tag: _StartTag) -> int:
        """Read a start tag from after its ``<``. Return the index of its ``>``."""
        source = self.source
        state = "TAG"
        name = ""
        p = start
        while True:
            c = source[p : p + 1]
            if state == "TAG" and c == "<":
                raise _RecoverableError(f"unexpected < in tag name: {source[start:p]}")
            if c == "=":
                if state == "ATTR":
                    name = source[start:p]
                elif state != "ATTR_SPACE":
                    raise _RecoverableError("attribute equal must after attrName")
                state = "EQ"
            elif c and c in "'\"":
                if state in ("EQ", "ATTR"):
                    if state == "ATTR":
                        self.report('attribute value must after "="')
                        name = source[start:p]
                    start = p + 1
                    p = source.find(c, start)
                    if p < 0:
                        raise _RecoverableError(f"attribute value no end '{c}' match")
                    self._add_attribute(tag, name, source[start:p])
                elif state == "UNQUOTED":
                    self._add_attribute(tag, name, source[start:p])
                    self.report(f'attribute "{name}" missed start quot({c})!!')
                    start = p + 1
                else:
                    raise _RecoverableError('attribute value must after "="')
                state = "ATTR_END"
            elif c == "/":
                if state in ("TAG", "ATTR_END", "TAG_SPACE", "TAG_CLOSE"):
                    if state == "TAG":
                        tag.set_name(source[start:p])
                    state = "TAG_CLOSE"
                    tag.closed = True
                elif state == "ATTR_SPACE":
                    tag.closed = True
                elif state == "EQ":
                    raise _RecoverableError("attribute invalid close char('/')")
            elif c == "":
                self.report("unexpected end of input")
                if state == "TAG":
                    tag.set_name(source[start:p])
                return p
            elif c == ">":
                if state == "TAG":
                    tag.set_name(source[start:p])
                elif state == "EQ":
                    raise self.fatal("AttValue: ' or \" expected")
                elif state in ("UNQUOTED", "ATTR", "ATTR_SPACE"):
                    value = name
                    if state != "ATTR_SPACE":
                        value = source[start:p]
                        if value.endswith("/"):
                            tag.closed = True
                            value = value[:-1]
                    if state == "UNQUOTED":
                        self.report(f'attribute "{value}" missed quot(")!')
                        self._add_attribute(tag, name, value)
                    else:
                        self.report(f'attribute "{value}" missed value!! "{value}" instead!!')
                        self._add_attribute(tag, value, value)
                return p
            elif c <= " " or c == "\x80":
                if state == "TAG":
                    tag.set_name(source[start:p])
                    state = "TAG_SPACE"
                elif state == "ATTR":
                    name = source[start:p]
                    state = "ATTR_SPACE"
                elif state == "UNQUOTED":
                    value = source[start:p]
                    self.report(f'attribute "{value}" missed quot(")!!')
                    self._add_attribute(tag, name, value)
                    state = "TAG_SPACE"
                elif state == "ATTR_END":
                    state = "TAG_SPACE"
            elif state == "ATTR_SPACE":
                self.report(f'attribute "{name}" missed value!! "{name}" instead2!!')
                self._add_attribute(tag, name, name)
                start = p
                state = "ATTR"
            elif state in ("ATTR_END", "TAG_SPACE"):
                if state == "ATTR_END":
                    self.report(f'attribute space is required"{name}"!!')
                start = p
                state = "ATTR"
            elif state == "EQ":
                start = p
                state = "UNQUOTED"
            elif state == "TAG_CLOSE":
                raise _RecoverableError("elements closed character '/' and '>' must be connected to")
            p += 1

    def _processing_instruction(self, start: int) -> int:
        rest = self.source[start:]
        match = _PI.match(rest)
        if not match:
            raise self.fatal(f"Invalid processing instruction starting at position {start}")
        if match.group(1).lower() == "xml":
            if start > 0:
                raise self.fatal(f"processing instruction at position {start} is an xml declaration")
            if not _XML_DECL.test(rest):
                raise self.fatal("xml declaration is not well-formed")
        self._append(_XmlNode(None, None))
        return start + match.end()

    def _grammar_end(self, production: str, index: int) -> int:
        """Index after ``production`` at ``index``, or -1."""
        match = js_re(_GRAMMAR[production], "").py.match(self.source, index)
        return match.end() if match else -1

    def _skip_blanks(self, index: int) -> int:
        while self.source[index : index + 1] and self.source[index] in _XML_SPACE:
            index += 1
        return index

    def _declaration(self, start: int) -> int:
        kind = self.source[start + 2 : start + 3]
        if kind == "-":
            end = self._grammar_end("Comment", start)
            if end < 0:
                raise self.fatal(f"comment is not well-formed at position {start}")
            self._append(_XmlNode(None, None))
            return end
        if kind == "[":
            end = self._grammar_end("CDSect", start)
            if end < 0:
                raise self.fatal(f"Invalid CDATA starting at position {start}")
            if self.current is None:
                raise self.fatal("CDATA outside of element")
            if end - start > len("<![CDATA[]]>"):
                self._append(_XmlNode(None, None))
            return end
        if kind == "D":
            return self._doctype(start)
        raise self.fatal(f'Not well-formed XML starting with "<!" at position {start}')

    def _doctype(self, start: int) -> int:
        source = self.source
        if self.root is not None:
            raise self.fatal(f"Doctype not allowed inside or after documentElement at position {start}")
        if not source.startswith("<!DOCTYPE", start):
            raise self.fatal(f"Expected <!DOCTYPE at position {start}")
        index = start + len("<!DOCTYPE")
        name_start = self._skip_blanks(index)
        if name_start == index or name_start == len(source):
            raise self.fatal(f"Expected whitespace after <!DOCTYPE at position {name_start}")
        index = self._grammar_end("Name", name_start)
        if index < 0:
            raise self.fatal(f"doctype name missing or contains unexpected characters at position {name_start}")
        name = source[name_start:index]
        index = self._skip_blanks(index)
        if source.startswith(("PUBLIC", "SYSTEM"), index):
            match = _EXTERNAL_ID.match(source[index:])
            if not match:
                raise self.fatal(f"doctype external id is not well-formed at position {index}")
            index = self._skip_blanks(index + match.end())
        if source.startswith("[", index):
            index = self._skip_blanks(self._internal_subset(index + 1))
        if not source.startswith(">", index):
            raise self.fatal(f"doctype not terminated with > at position {index}")
        if not _QNAME_EXACT.test(name):
            raise self._dom_error(f'invalid character in qualified name "{name}"')
        if self.has_doctype:
            raise self._dom_error("Only one doctype is allowed")
        self.has_doctype = True
        return index + 1

    def _internal_subset(self, index: int) -> int:
        source = self.source
        productions = {
            "<!EL": "elementdecl",
            "<!EN": "EntityDecl",
            "<!A": "AttlistDecl",
            "<!N": "NotationDecl",
            "<!-": "Comment",
            "%": "PEReference",
        }
        while index < len(source):
            index = self._skip_blanks(index)
            if source.startswith("]", index):
                return index + 1
            if source.startswith("<?", index):
                match = _PI.match(source[index:])
                if not match or match.group(1).lower() == "xml":
                    raise self.fatal(f"processing instruction is not well-formed at position {index}")
                index += match.end()
                continue
            production = next((p for start, p in productions.items() if source.startswith(start, index)), None)
            end = self._grammar_end(production, index) if production else -1
            if end < 0:
                raise self.fatal(f"Error in internal subset at position {index}")
            index = end
        raise self.fatal("doctype internal subset is not well-formed, missing ]")


def _from_char_code(digits: str) -> str:
    """``String.fromCharCode`` as xmldom calls it, for ``65`` or ``x41``."""
    try:
        number = float(int(digits[1:], 16)) if digits[0] == "x" else float(digits)
    except OverflowError:
        number = math.inf
    if number <= 0xFFFF:
        return chr(int(number))
    # Bit operators convert to a signed 32-bit integer.
    code = 0 if math.isinf(number) else int(number) - 0x10000
    high = (code & 0xFFFFFFFF) >> 10
    if code & 0x80000000:
        high -= 1 << 22
    return _join_surrogates(chr((0xD800 + high) & 0xFFFF) + chr(0xDC00 + (code & 0x3FF)))


# Repairing malformed attributes

_NAMED_MISSING_VALUE = js_re(r'/attribute "([^"]+)" missed value/')
_GENERIC_MISSING_VALUE = js_re(r"""/(\<.* )(\w+=(?!\"|\'))(.*\>)/gm""")


class _Repairer:
    """Strips attributes without a value from the source as the parser reports them."""

    def __init__(self, xml: str):
        self.xml = xml
        self.repaired = False

    def on_error(self, message: str) -> None:
        if not ("attribute" in message and "missed" in message) and "AttValue: ' or \" expected" not in message:
            return
        self.repaired = True
        named = _NAMED_MISSING_VALUE.match(message)
        if named:
            name = named.group(1)
            pattern = js_re(f"({name}=(?!(\"|')))|({name}(?!(\"|')))", "gm")
            self.xml = pattern.replace(self.xml, "")
            return
        while _GENERIC_MISSING_VALUE.test(self.xml):
            self.xml = _GENERIC_MISSING_VALUE.replace(self.xml, "$1$3")

    def parse(self) -> _XmlNode | None:
        try:
            return _XmlParser(self.xml, self.on_error).parse()
        except _FatalError:
            return None


def _parse_math_elements(mathml: str) -> list[MathNode]:
    xml = js_re(r"/\n|\r\n|\r/g").replace(mathml, "")
    repairer = _Repairer(js_re(r"/mml:/g").replace(xml, ""))
    document = repairer.parse()
    if repairer.repaired:
        document = repairer.parse()
    if document is None:
        return []
    roots = []
    stack = [document]
    while stack:
        node = stack.pop()
        if node.tag == "math":
            roots.append(_to_math_node(node))
        stack.extend(reversed(node.children))
    return roots


def _to_math_node(root: _XmlNode) -> MathNode:
    result: list[MathNode] = []
    stack = [(root, result)]
    while stack:
        element, target = stack.pop()
        if element.tag is None:
            continue
        attributes = {name: "" if value == name else value for name, value in element.attributes.values()}
        value = "" if element.has_non_text else _join_surrogates("".join(element.text))
        node = MathNode(element.tag, value, [], attributes)
        target.append(node)
        stack.extend((child, node.children) for child in reversed(element.children))
    return result[0]


# Tree passes

_DOUBLE_BARS = frozenset(["||", "‖", "∥"])
_OPENERS = frozenset("([{")
_CLOSERS = frozenset(")]}")
_BARS = _DOUBLE_BARS | {"|"}


def _fence(node: MathNode, glyphs: frozenset[str]) -> str | None:
    """The trimmed text of an ``<mo>`` that is one of ``glyphs``."""
    if node.name != "mo":
        return None
    value = trim(node.value)
    return value if value in glyphs else None


def _make_fence(opener: MathNode, closer: MathNode, content: list[MathNode]) -> MathNode:
    child = content[0] if len(content) == 1 else MathNode("mrow", "", content, {})
    return MathNode("mfenced", "", [child], {"open": trim(opener.value), "close": trim(closer.value)})


def _script_base_closer(child: MathNode, opener: MathNode) -> MathNode | None:
    """The closing bar inside the base of a script, as in ``‖P‖_F``."""
    bar = _fence(opener, _BARS)
    if bar is None or child.name not in ("msub", "msup", "msubsup") or not child.children:
        return None
    base = child.children[0]
    if base.name == "mrow" and len(base.children) == 1:
        base = base.children[0]
    return base if _fence(base, _BARS) == bar else None


def _pair_fences(children: list[MathNode]) -> list[MathNode]:
    """Nest each pair of sibling fence operators into an ``<mfenced>``."""
    root: list[MathNode] = []
    frames: list[tuple[MathNode, list[MathNode]]] = []
    current = root
    for child in children:
        opener = frames[-1][0] if frames else None
        bar = _fence(child, _BARS)
        closes_bar = bar is not None and opener is not None and _fence(opener, _BARS) == bar
        if _fence(child, _OPENERS) or (bar and not closes_bar):
            current = []
            frames.append((child, current))
            continue
        closer = None
        if opener is not None:
            if closes_bar or (_fence(child, _CLOSERS) and _fence(opener, _OPENERS)):
                closer = child
            else:
                closer = _script_base_closer(child, opener)
        if opener is None or closer is None:
            current.append(child)
            continue
        _, content = frames.pop()
        current = frames[-1][1] if frames else root
        fence = _make_fence(opener, closer, content)
        if closer is not child:
            fence = MathNode(child.name, child.value, [fence, *child.children[1:]], child.attributes)
        current.append(fence)
    for opener, content in frames:
        root.append(opener)
        root.extend(content)
    return root


def _normalize_fences(root: MathNode) -> None:
    stack = [root]
    while stack:
        node = stack.pop()
        node.children = _pair_fences(node.children)
        stack.extend(node.children)


def _is_linear_system(node: MathNode) -> bool:
    """Whether ``node`` is a row of ``{``, a table and an optional empty operator."""
    children = node.children
    if node.name != "mrow" or len(children) not in (2, 3):
        return False
    if children[0].name != "mo" or trim(children[0].value) != "{" or children[1].name != "mtable":
        return False
    return len(children) == 2 or (children[2].name == "mo" and trim(children[2].value) == "")


def _annotate_tables(root: MathNode) -> None:
    """Flag the tables and rows that must write their own LaTeX environment."""
    stack = [(root, False, False)]
    while stack:
        node, inside_table, wrapped = stack.pop()
        if node.name == "mtable":
            if inside_table:
                node.attributes["innerTable"] = "innerTable"
            elif not wrapped:
                node.attributes["bareTable"] = "bareTable"
        if node.name == "mtr" and not inside_table:
            node.attributes["bareRow"] = "bareRow"
        inside_table = inside_table or node.name == "mtable"
        wrapped = wrapped or node.name == "mfenced"
        system_table = node.children[1] if _is_linear_system(node) else None
        for child in node.children:
            stack.append((child, inside_table, wrapped or child is system_table))


def _tree_to_latex(root: MathNode) -> str:
    _normalize_fences(root)
    _annotate_tables(root)
    order = []
    stack = [root]
    while stack:
        node = stack.pop()
        order.append(node)
        stack.extend(node.children)
    for node in reversed(order):
        if node.name in _OBJECT_PROTOTYPE_KEYS:
            raise MathMLConversionError(f"no converter for <{node.name}>")
        node.latex = _CONVERTERS.get(node.name, _spaced)(node)
    return root.latex


# Text

_ALPHANUMERIC = js_re(r"/[a-zA-Z0-9]/")
_ACCENTED = {
    char: f"\\{_TABLES['accentToLTXCmd'][entry['accent']]}{{{entry['char']}}}"
    for char, entry in _TABLES["vowelsWithAccents"].items()
    if entry["accent"] in _TABLES["accentToLTXCmd"]
}
_SPECIAL_FONT = {
    char: f"\\{entry['fontCmd']}{{{entry['letter']}}}"
    for char, entry in _TABLES["specialFontChars"].items()
    if char not in _TABLES["vowelsWithAccents"]
}
_FALLBACK = {**_SPECIAL_FONT, **_ACCENTED}
_NUMBERS = _TABLES["mathNumberByGlyph"]
_SYMBOLS = {**_NUMBERS, **_TABLES["allMathSymbolsByGlyph"], **_TABLES["allMathSymbolsByChar"]}
_OPERATORS = {**_NUMBERS, **_TABLES["allMathOperatorsByGlyph"], **_TABLES["allMathOperatorsByChar"]}

_FONTS = {
    "bold": ["mathbf"],
    "italic": ["mathit"],
    "bold-italic": ["mathbf", "mathit"],
    "double-struck": ["mathbb"],
    "bold-fraktur": ["mathbf", "mathfrak"],
    "script": ["mathcal"],
    "bold-script": ["mathbf", "mathcal"],
    "fraktur": ["mathfrak"],
    "sans-serif": ["mathsf"],
    "bold-sans-serif": ["mathbf", "mathsf"],
    "sans-serif-italic": ["mathsf", "mathit"],
    "sans-serif-bold-italic": ["mathbf", "mathsf", "mathit"],
    "monospace": ["mathtt"],
}
_TEXT_FONTS = {
    "bold": ["textbf"],
    "italic": ["textit"],
    "bold-italic": ["textbf", "textit"],
    "double-struck": ["mathbb"],
    "monospace": ["mathtt"],
    "bold-fraktur": ["mathfrak"],
    "fraktur": ["mathfrak"],
}


def _apply_fonts(commands: list[str], text: str) -> str:
    for command in reversed(commands):
        text = f"\\{command}{{{text}}}"
    return text


def _collapse_spaces(text: str) -> str:
    return js_re(r"/\s+/g").replace(text, " ")


def _utf8_to_latex(text: str) -> str:
    return text if _ALPHANUMERIC.test(text) else _FALLBACK.get(text, text)


def _lookup(table: dict[str, str], text: str) -> str:
    return table[text] if text in table else _utf8_to_latex(text)


def _identifier(text: str, variant: str | None) -> str:
    text = _collapse_spaces(text)
    if text == " ":
        return _lookup(_SYMBOLS, text)
    symbol = _lookup(_SYMBOLS, trim(text))
    converted = _utf8_to_latex(symbol)
    if converted != symbol:
        return converted
    return _apply_fonts(_FONTS.get(variant or "", []), symbol)


def _mi(node: MathNode) -> str:
    return _identifier(node.value, node.attributes.get("mathvariant"))


def _mo(node: MathNode) -> str:
    return _lookup(_OPERATORS, trim(_collapse_spaces(node.value)))


def _mn(node: MathNode) -> str:
    text = trim(_collapse_spaces(node.value))
    return _NUMBERS.get(text) or text


def _mtext(node: MathNode) -> str:
    fonts = _TEXT_FONTS.get(node.attributes.get("mathvariant", ""), ["text"])

    def convert_run(match: re.Match[str]) -> str:
        return _apply_fonts(fonts, match.group(1)) if match.group(1) else _identifier(match.group(0), None)

    return js_re(r"/([a-zA-Z0-9 ]+)|[^]/g").replace(node.value, convert_run)


# Elements


def _join(children: list[MathNode], separator: str = " ") -> str:
    return separator.join(child.latex for child in children)


def _is_one_char(text: str) -> bool:
    """``text.length === 1``, which counts UTF-16 units."""
    return len(text) == 1 and text <= "\uffff"


def _parenthesize(text: str) -> str:
    return text if not text or _is_one_char(text) else f"\\left({text}\\right)"


def _expect_children(node: MathNode, count: int) -> list[str]:
    if len(node.children) != count:
        raise MathMLConversionError(
            f"{node.name} tag must have exactly {count} children. It's actually {len(node.children)}"
        )
    return [child.latex for child in node.children]


def _spaced(node: MathNode) -> str:
    return _join(node.children)


def _math(node: MathNode) -> str:
    return _collapse_spaces(_join(node.children))


def _msqrt(node: MathNode) -> str:
    return f"\\sqrt{{{_join(node.children)}}}"


def _wrap_fences(text: str, open_: str, close: str) -> str:
    def delimiter(glyph: str) -> str:
        return "\\|" if glyph in _DOUBLE_BARS else {"{": "\\{", "}": "\\}"}.get(glyph, glyph)

    return f"\\left{delimiter(open_)}{text}\\right{delimiter(close)}"


_MATRICES = {("(", ")"): "pmatrix", ("[", "]"): "bmatrix", ("{", "}"): "Bmatrix", ("|", "|"): "vmatrix"}


def _has_descendant_table(node: MathNode) -> bool:
    stack = list(node.children)
    while stack:
        element = stack.pop()
        if element.name == "mtable":
            return True
        stack.extend(element.children)
    return False


def _mfenced(node: MathNode) -> str:
    open_ = node.attributes.get("open", "")
    close = node.attributes.get("close", "")
    if _has_descendant_table(node):
        if open_ == close:
            command = "Vmatrix" if open_ in _DOUBLE_BARS else _MATRICES.get((open_, close), "bmatrix")
        else:
            command = _MATRICES.get((open_, close), "matrix")
        matrix = f"\\begin{{{command}}}\n{_join(node.children, '')}\n\\end{{{command}}}"
        return _wrap_fences(matrix, open_, close) if command == "matrix" else matrix

    separators = node.attributes.get("separators", ",") or [""]
    text = ""
    for index, child in enumerate(node.children):
        text += child.latex
        if index < len(node.children) - 1:
            text += separators[min(index, len(separators) - 1)]
    return _wrap_fences(text, open_ or "(", close or ")")


_LENGTH = js_re(r"/^(-?\d*\.?\d+)\s*([a-z%]*)$/")
_TEX_UNITS = frozenset(["pt", "pc", "in", "cm", "mm", "em", "ex", "bp", "dd", "cc"])
_RULE_THICKNESS_PT = 0.4


def _js_number(value: float) -> str:
    """``String(value)``."""
    if math.isinf(value):
        return "Infinity" if value > 0 else "-Infinity"
    if value == 0:
        return "0"
    if 1e-6 <= abs(value) < 1e21:
        text = format(Decimal(repr(value)), "f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    mantissa, exponent = format(Decimal(repr(value)).normalize(), "e").split("e")
    return f"{mantissa}e{int(exponent):+d}"


def _points(value: float) -> str:
    scaled = value * 10000
    if abs(scaled) < 2**52:
        floor = math.floor(scaled)
        scaled = floor + (scaled - floor >= 0.5)
    return f"{_js_number(scaled / 10000)}pt"


def _line_thickness(raw: str) -> str | None:
    """The TeX length for ``linethickness``, or ``None`` for the default bar."""
    value = trim(raw).lower()
    if value == "thin":
        return _points(_RULE_THICKNESS_PT * 0.5)
    if value == "thick":
        return _points(_RULE_THICKNESS_PT * 2)
    match = _LENGTH.match(value)
    amount = parse_float(match.group(1)) if match else None
    if match is None or amount is None:
        return None
    unit = match.group(2)
    if amount == 0:
        return "0pt"
    if unit == "":
        return None if amount == 1 else _points(amount * _RULE_THICKNESS_PT)
    if unit == "px":
        return _points(amount * 0.75)
    if unit == "%":
        return _points((amount / 100) * _RULE_THICKNESS_PT)
    return f"{_js_number(amount)}{unit}" if unit in _TEX_UNITS else None


def _mfrac(node: MathNode) -> str:
    numerator, denominator = _expect_children(node, 2)
    if node.attributes.get("bevelled"):
        return f"{_parenthesize(numerator)}/{_parenthesize(denominator)}"
    thickness = _line_thickness(node.attributes.get("linethickness", ""))
    if thickness is not None:
        return f"\\genfrac{{}}{{}}{{{thickness}}}{{}}{{{numerator}}}{{{denominator}}}"
    return f"\\frac{{{numerator}}}{{{denominator}}}"


def _mroot(node: MathNode) -> str:
    content, index = _expect_children(node, 2)
    return f"\\sqrt[{index}]{{{content}}}"


def _maction(node: MathNode) -> str:
    if node.attributes.get("actiontype") in (None, "", "toggle"):
        return _join(node.children, " \\Longrightarrow ")
    return node.children[0].latex if node.children else ""


_ENCLOSURES = {
    "actuarial": ("\\overline{\\left.", "\\right|}"),
    "radical": ("\\sqrt{", "}"),
    "box": ("\\boxed{", "}"),
    "roundedbox": ("\\boxed{", "}"),
    "circle": ("\\boxed{", "}"),
    "left": ("\\left|", ""),
    "right": ("", "\\right|"),
    "top": ("\\overline{", "}"),
    "bottom": ("\\underline{", "}"),
    "updiagonalstrike": ("\\cancel{", "}"),
    "downdiagonalstrike": ("\\bcancel{", "}"),
    "updiagonalarrow": ("\\cancelto{}{", "}"),
    "verticalstrike": ("\\hcancel{", "}"),
    "horizontalstrike": ("\\hcancel{", "}"),
    "madruwb": ("\\underline{", "\\right|}"),
    "phasorangle": ("{\\angle \\underline{", "}}"),
}


def _menclose(node: MathNode) -> str:
    before, after = _ENCLOSURES.get(node.attributes.get("notation", ""), ("\\overline{\\left.\\right)", "}"))
    return before + _join(node.children) + after


def _merror(node: MathNode) -> str:
    return f"\\color{{red}}{{{_join(node.children)}}}"


def _empty(node: MathNode) -> str:
    return ""


def _script_base(node: MathNode) -> str:
    base = node.children[0]
    return base.latex if len(base.children) <= 1 else _parenthesize(base.latex)


def _msup(node: MathNode) -> str:
    _, exponent = _expect_children(node, 2)
    return f"{_script_base(node)}^{{{exponent}}}"


def _msub(node: MathNode) -> str:
    _, subscript = _expect_children(node, 2)
    return f"{_script_base(node)}_{{{subscript}}}"


def _msubsup(node: MathNode) -> str:
    _, subscript, superscript = _expect_children(node, 3)
    return f"{_script_base(node)}_{{{subscript}}}^{{{superscript}}}"


def _script_pairs(scripts: list[MathNode], is_prescript: bool) -> str:
    texts = ["" if script.name == "none" else script.latex for script in scripts] + [""]
    out = ""
    attaches_to_base = not is_prescript
    for sub, sup in zip(texts[::2], texts[1::2]):
        pair = (f"_{{{sub}}}" if sub else "") + (f"^{{{sup}}}" if sup else "")
        if pair:
            out += pair if attaches_to_base else "{}" + pair
            attaches_to_base = False
    return out


def _mmultiscripts(node: MathNode) -> str:
    if not node.children:
        raise MathMLConversionError(f"{node.name} tag must have at least 1 children. It's actually 0")
    base = node.children[0].latex
    if not _is_one_char(base):
        base = f"{{{base}}}"
    scripts = node.children[1:]
    marker = next((i for i, script in enumerate(scripts) if script.name == "mprescripts"), len(scripts))
    return _script_pairs(scripts[marker + 1 :], True) + base + _script_pairs(scripts[:marker], False)


def _munderover(node: MathNode) -> str:
    base, under, over = _expect_children(node, 3)
    return f"{base}_{{{under}}}^{{{over}}}"


def _under_or_over(node: MathNode) -> str:
    content, accent = _expect_children(node, 2)
    if accent in ("\\hat", "\\bar", "\\underbrace", "\\overbrace"):
        return f"{accent}{{{content}}}"
    command = "\\underset" if node.name == "munder" else "\\overset"
    return f"{command}{{{accent}}}{{{content}}}"


def _is_equation_alignment(table: MathNode) -> bool:
    rows = [child for child in table.children if child.name == "mtr"]
    cells = [child for row in rows for child in row.children if child.name == "mtd"]
    tokens: set[str] = set()
    for element in [table, *rows, *cells]:
        tokens.update(js_re(r"/\s+/").split(trim(element.attributes.get("columnalign", ""))))
    return {"right", "left"} <= tokens


def _mtable(node: MathNode) -> str:
    rows = _join(node.children, " \\\\\n")
    if node.attributes.get("innerTable"):
        environment = "matrix"
    elif node.attributes.get("bareTable"):
        environment = "aligned" if _is_equation_alignment(node) else "matrix"
    else:
        return rows
    return f"\\begin{{{environment}}}{rows}\\end{{{environment}}}"


def _mtr(node: MathNode) -> str:
    row = _join(node.children, " & ")
    return f"\\begin{{matrix}}{row}\\end{{matrix}}" if node.attributes.get("bareRow") else row


def _mrow(node: MathNode) -> str:
    if _is_linear_system(node):
        rows = _join(node.children[1].children, " \\\\ ")
        return f"\\begin{{cases}} {rows} \\end{{cases}}"
    return _join(node.children)


def _mspace(node: MathNode) -> str:
    return " \\\\ " if node.attributes.get("linebreak") == "newline" else " "


_CONVERTERS: dict[str, Callable[[MathNode], str]] = {
    "math": _math,
    "mi": _mi,
    "mo": _mo,
    "mn": _mn,
    "msqrt": _msqrt,
    "mfenced": _mfenced,
    "mfrac": _mfrac,
    "mroot": _mroot,
    "maction": _maction,
    "menclose": _menclose,
    "merror": _merror,
    "mphantom": _empty,
    "msup": _msup,
    "msub": _msub,
    "msubsup": _msubsup,
    "mmultiscripts": _mmultiscripts,
    "mtext": _mtext,
    "munderover": _munderover,
    "mtable": _mtable,
    "mtr": _mtr,
    "mover": _under_or_over,
    "munder": _under_or_over,
    "mrow": _mrow,
    "mspace": _mspace,
    "void": _empty,
}

# Upstream finds these element names on Object.prototype and fails to construct them.
_OBJECT_PROTOTYPE_KEYS = frozenset(
    [
        "constructor",
        "hasOwnProperty",
        "isPrototypeOf",
        "propertyIsEnumerable",
        "toLocaleString",
        "toString",
        "valueOf",
        "__defineGetter__",
        "__defineSetter__",
        "__lookupGetter__",
        "__lookupSetter__",
        "__proto__",
    ]
)
