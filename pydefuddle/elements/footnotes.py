"""Port of upstream ``src/elements/footnotes.ts``."""

from __future__ import annotations

import math
from collections.abc import Callable, Container, Iterable
from dataclasses import dataclass, field

from pydefuddle._js import js_re, parse_int, trim
from pydefuddle.constants import BLOCK_LEVEL_ELEMENTS, FOOTNOTE_INLINE_REFERENCES, FOOTNOTE_LIST_SELECTORS
from pydefuddle.dom import Document, Element, Node, Text
from pydefuddle.standardize import remove_orphaned_dividers
from pydefuddle.utils.dom import parse_html, transfer_content

# Heading text that opens a loose footnote section
FOOTNOTE_SECTION_RE = js_re(r"/^(foot\s*notes?|end\s*notes?|notes?|references?)$/i")

_BACKREF_SYMBOLS = js_re(r"/^[\^\u21A9\u21A5\u2191\u21B5\u2934\u2935\u23CE]+$/")
_VARIATION_SELECTORS = js_re(r"/\uFE0E|\uFE0F/g")
_CITE_REF = js_re(r"/^#cite_ref-/")
# A number with optional brackets or parentheses, such as "1", "[1]" or "([1])". Group 1 is the number.
_FOOTNOTE_MARKER = js_re(r"/^\[?\(?(\d{1,4})\)?\]?$/")
# Text that parseInt turns into a number >= 1 that prints as the same text. Fifteen digits
# keep it below JavaScript's integer precision limit.
_PLAIN_NUMBER = js_re(r"/^[1-9]\d{0,14}$/")
_HEADING_TAG = js_re(r"/^h[1-6]$/")
_FOOTNOTE_NAME = js_re(r"/footnote/i")
_LEADING_SPACE = js_re(r"/^\s+/")
_LEADING_NUMBER = js_re(r"/^\d+\.\s*/")
_LEADING_DOT = js_re(r"/^\s*\.\s*/")
_ID_ANCHOR_TEXT = js_re(r"/^\d+[.)]*\s*$/")
_BARE_BACKREF_TEXT = js_re(r"/^[\s\^,.;]*$/")
_NON_DIGITS = js_re(r"/\D/g")
_WIKIDOT_ID = js_re(r"/^footnote-(\d+)$/")
_WORD_BACKREF = js_re(r"/^_ftnref(\d+)$/")
_GOOGLE_DOCS_ID = js_re(r"/^ftnt(\d+)$/")
_CITE_NOTE = js_re(r"/cite_note-(.+)/")
_CITE_NOTE_OR_REF = js_re(r"/(?:cite_note|cite_ref)-(.+)/")
_FOOTNOTEREF_ID = js_re(r"/^footnoteref-(\d+)$/")
_ARXIV_BIB = js_re(r"/bib\.bib(\d+)/")


def _href_fragment(anchor: Element | None) -> str:
    """The lower-case part of ``href`` after the last ``#``, or all of it without a ``#``."""
    href = (anchor.get_attribute("href") if anchor is not None else None) or ""
    return href.rsplit("#", 1)[-1].lower()


def _tag(el: Element) -> str:
    return el.tag_name.lower()


def _text(node: Node) -> str:
    return trim(node.text_content)


def _has_class(el: Element, name: str) -> bool:
    return el.class_list.contains(name)


@dataclass
class _Footnote:
    content: Element
    original_id: str
    refs: list[str] = field(default_factory=list)


_Footnotes = dict[int, _Footnote]
_Numbered = list[tuple[int, Element]]


def _entries(footnotes: _Footnotes) -> list[tuple[int, _Footnote]]:
    # JavaScript objects list integer keys in ascending order.
    return sorted(footnotes.items(), key=lambda item: item[0])


def _next_footnote_number(*collections: _Footnotes) -> int:
    return max((0, *(number for collection in collections for number in collection))) + 1


@dataclass
class _CollectState:
    footnotes: _Footnotes = field(default_factory=dict)
    processed_ids: set[str] = field(default_factory=set)
    count: int = 1

    def add(self, id_: str, content: Element, number: int | None = None) -> None:
        """Record a footnote under ``number``, or the next free one, unless the id is empty or known."""
        if not id_ or id_ in self.processed_ids:
            return
        key = self.count if number is None else number
        self.footnotes[key] = _Footnote(content, id_)
        self.processed_ids.add(id_)
        self.count = max(self.count, key + 1)


def _asciidoctor_id(el: Element) -> str:
    link = el.query_selector('a[id^="footnoteref-"]')
    match = _FOOTNOTEREF_ID.match(link.id) if link is not None else None
    return match[1] if match else ""


def _science_id(el: Element) -> str:
    xml_rid = el.get_attribute("data-xml-rid")
    if xml_rid:
        return xml_rid
    href = el.get_attribute("href") or ""
    return href.removeprefix("#core-") if href.startswith("#core-R") else ""


def _mediawiki_id(el: Element) -> str:
    id_ = ""
    for link in el.query_selector_all("a"):
        match = _CITE_NOTE_OR_REF.match((link.get_attribute("href") or "").rsplit("/", 1)[-1])
        if match:
            id_ = match[1].lower()
    return id_


def _footnote_reference_span_id(el: Element) -> str:
    # LessWrong puts the id on the span if data-footnote-id is missing.
    data_id = el.get_attribute("data-footnote-id") or ""
    if data_id:
        return data_id
    return el.id.removeprefix("fnref").lower() if el.id.startswith("fnref") else ""


# How to read the footnote id from an inline reference. The first matching selector wins.
# standardize_footnotes handles arXiv's ``cite.ltx_cite``, which can hold several references.
_INLINE_REF_EXTRACTORS: list[tuple[str, Callable[[Element], str]]] = [
    ("sup.footnoteref", _asciidoctor_id),
    # Nature.com
    ('a[id^="ref-link"]', _text),
    # Science.org
    ('a[role="doc-biblioref"]', _science_id),
    # Substack
    (
        "a.footnote-anchor, span.footnote-hovercard-target a",
        lambda el: el.id.replace("footnote-anchor-", "", 1).lower(),
    ),
    # MediaWiki
    ("sup.reference", _mediawiki_id),
    ('sup[id^="fnref:"], span[id^="fnref:"]', lambda el: el.id.removeprefix("fnref:").lower()),
    ('sup[id^="fnr"]', lambda el: el.id.removeprefix("fnr").lower()),
    ("sup.footnote-reference", lambda el: _href_fragment(el.query_selector('a[href^="#"]'))),
    ("span.footnote-reference", _footnote_reference_span_id),
    ("span.footnote-link", lambda el: el.get_attribute("data-footnote-id") or ""),
    ("a.citation", _text),
    ('a[id^="fnref"]', lambda el: el.id.removeprefix("fnref").lower()),
    # O'Reilly HTMLBook. The href can include a file name.
    ('a[data-type="noteref"]', _href_fragment),
]


def _inline_ref_id(el: Element) -> str:
    extract = next((extract for selector, extract in _INLINE_REF_EXTRACTORS if el.matches(selector)), None)
    footnote_id = extract(el) if extract else ""
    return footnote_id or (el.get_attribute("href") or "").removeprefix("#").lower()


def _make_ref_id(number: int, ref_count: int) -> str:
    return f"fnref:{number}-{ref_count + 1}" if ref_count > 0 else f"fnref:{number}"


def _merge_footnotes(target: _Footnotes, source: _Footnotes, reserved: _Footnotes) -> None:
    """Add the footnotes of ``source`` whose id is new. One whose number is taken moves to the end."""
    ids = {data.original_id.lower() for data in target.values()}
    for number, data in _entries(source):
        id_ = data.original_id.lower()
        if id_ in ids:
            continue
        if number in target or number in reserved:
            number = _next_footnote_number(target, reserved)
        target[number] = data
        ids.add(id_)


def _trim_leading_whitespace(parent: Node) -> None:
    first = parent.first_child
    if isinstance(first, Text):
        first.data = _LEADING_SPACE.replace(first.data, "")


def _bold_wrapped_sup(el: Element) -> Element | None:
    """The ``<sup>`` that a ``<b>`` or ``<strong>`` starts with."""
    first = el.first_child
    if _tag(el) in ("b", "strong") and isinstance(first, Element) and _tag(first) == "sup":
        return first
    return None


def _strip_marker_and_wrap(el: Element) -> Element:
    clone = el.clone_node(True)
    marker = clone.first_element_child
    if marker is not None:
        sup = _bold_wrapped_sup(marker)
        (marker if sup is None else sup).remove()
        _trim_leading_whitespace(clone if sup is None else marker)
    return _wrap(clone)


def _wrap(node: Node) -> Element:
    div = node.owner_document.create_element("div")
    div.append_child(node)
    return div


def _parse_footnote_num(el: Element) -> int | None:
    """The number in the ``<sup>`` or ``<strong>`` that ``el`` starts with."""
    first = el.first_child
    if not isinstance(first, Element):
        return None
    marker = _bold_wrapped_sup(first) or first
    if _tag(marker) not in ("sup", "strong"):
        return None
    return _plain_number(marker)


def _plain_number(el: Element) -> int | None:
    text = _text(el)
    return int(text) if _PLAIN_NUMBER.test(text) else None


def _numbered(elements: Iterable[Element]) -> _Numbered:
    return [(number, el) for el in elements if (number := _parse_footnote_num(el)) is not None]


def _cross_validate(element: Element, paragraphs: _Numbered) -> bool:
    """True if at least two of the numbers also occur in a plain ``<sup>`` outside the paragraphs."""
    numbers = {number for number, _ in paragraphs}
    matched = set()
    for sup in element.query_selector_all("sup"):
        if any(el.contains(sup) for _, el in paragraphs) or sup.query_selector("a") is not None:
            continue
        number = _plain_number(sup)
        if number in numbers:
            matched.add(number)
    return len(matched) >= 2


def _is_section_heading(el: Element) -> bool:
    return _HEADING_TAG.test(_tag(el)) and FOOTNOTE_SECTION_RE.test(_text(el))


def _find_loose_footnote_paragraphs(element: Element) -> tuple[_Numbered, list[Element]] | None:
    """Numbered paragraphs that define footnotes, and the elements to remove with them."""
    all_ps = element.query_selector_all("p")
    # The parent of the last paragraph, for nested layouts such as Next.js
    container = (all_ps[-1].parent_element or element) if all_ps else element
    children = container.children

    # Strategy 1: everything after the last <hr>
    last_hr = next((i for i in range(len(children) - 1, -1, -1) if _tag(children[i]) == "hr"), None)
    if last_hr is not None:
        paragraphs = _numbered(children[last_hr + 1 :])
        if len(paragraphs) >= 2 and _cross_validate(element, paragraphs):
            return paragraphs, children[last_hr:]

    # Strategy 2: trailing numbered paragraphs
    trailing: _Numbered = []
    first_index = -1
    for i in range(len(children) - 1, -1, -1):
        child = children[i]
        tag = _tag(child)
        if tag == "p":
            number = _parse_footnote_num(child)
            if number is None:
                break
            trailing.insert(0, (number, child))
            first_index = i
        elif tag not in ("ul", "ol", "blockquote"):
            break
    if len(trailing) >= 2 and _cross_validate(element, trailing):
        to_remove = children[first_index:]
        prev = trailing[0][1].previous_element_sibling
        if prev is not None and _is_section_heading(prev):
            to_remove.insert(0, prev)
        return trailing, to_remove

    # Strategy 3: numbered paragraphs in the second half, with other content after them
    scattered = _numbered(all_ps[len(all_ps) // 2 :])
    if len(scattered) >= 2 and _cross_validate(element, scattered):
        return scattered, [el for _, el in scattered]
    return None


def _is_backref_link(el: Element) -> bool:
    if _tag(el) != "a":
        return False
    text = _VARIATION_SELECTORS.replace(_text(el), "")
    if _BACKREF_SYMBOLS.test(text) or _has_class(el, "footnote-backref"):
        return True
    # MediaWiki footnotes with several references: <a href="#cite_ref-...">3.0</a>
    return _CITE_REF.test(el.get_attribute("href") or "")


def _remove_backrefs(el: Element) -> None:
    for a in el.query_selector_all("a"):
        if _is_backref_link(a):
            parent = a.parent_element
            if parent is not None and _tag(parent) == "sup" and len(parent.children) == 1:
                parent.remove()
            else:
                a.remove()
    # A bare "^" before the numbered links of a footnote with several references
    while isinstance(first := el.first_child, Text) and "^" in first.data and _BARE_BACKREF_TEXT.test(first.data):
        first.remove()
    # Only whitespace goes at the end. A "." there closes the footnote's last sentence.
    while isinstance(last := el.last_child, Text) and not trim(last.data):
        last.remove()


def _child_anchor_id(el: Element) -> str:
    anchor = el.query_selector("a[id], a[name]")
    if anchor is None:
        return ""
    return (anchor.id or anchor.get_attribute("name") or "").lower()


def _list_item_id_and_content(li: Element) -> tuple[str, Element]:
    # Science.org
    citations = li.query_selector(".citations")
    if citations is not None and citations.id.lower().startswith("r"):
        return citations.id.lower(), citations.query_selector(".citation-content") or li

    raw_id = li.id.lower()
    # "fn:" must come before "fn", or "fn:3" would become ":3".
    for prefix in ("bib.bib", "fn:", "fn"):
        if raw_id.startswith(prefix):
            return raw_id[len(prefix) :], li
    # Nature.com
    counter = li.get_attribute("data-counter")
    if counter is not None:
        return counter.removesuffix(".").lower(), li
    match = _CITE_NOTE.match(raw_id.rsplit("/", 1)[-1])
    return (match[1] if match else raw_id), li


def _footnotes_by_container(element: Element, fragments: Container[str]) -> dict[Element, dict[str, Element]]:
    """For each ancestor below ``element``, the first element in it that carries each fragment's id.

    Upstream scans each container separately. One pass gives the same elements in the same order.
    """
    out: dict[Element, dict[str, Element]] = {}
    for el in element.query_selector_all("li, p, div"):
        id_ = el.id.lower() or _child_anchor_id(el)
        if id_ not in fragments:
            continue
        container = el.parent_element
        while container is not None and container is not element:
            out.setdefault(container, {}).setdefault(id_, el)
            container = container.parent_element
    return out


def _split_on_breaks(block: Element) -> list[list[Node]]:
    segments: list[list[Node]] = [[]]
    for node in block.child_nodes:
        if isinstance(node, Element) and _tag(node) == "br":
            segments.append([])
        else:
            segments[-1].append(node)
    return [segment for segment in segments if segment]


def _leading_anchor(nodes: list[Node]) -> Element | None:
    """The anchor with a name or id that ``nodes`` start with, ignoring whitespace and comments."""
    for node in nodes:
        if isinstance(node, Text) and trim(node.data):
            return None
        if isinstance(node, Element):
            return node if _tag(node) == "a" and (node.has_attribute("name") or node.id) else None
    return None


def _replace_container_preserving_text(container: Element, footnote_ref: Element) -> None:
    children = container.child_nodes
    direct_text = trim("".join(n.data for n in children if isinstance(n, Text)))
    if direct_text and any(isinstance(n, Element) for n in children):
        container.replace_with(direct_text, footnote_ref)
    else:
        container.replace_with(footnote_ref)


def _find_outer_footnote_container(el: Element) -> Element:
    current = el
    parent = el.parent_element
    while parent is not None:
        tag = _tag(parent)
        if tag not in ("span", "sup"):
            break
        # Stop at a span that also holds other content
        if tag == "span" and any(
            (isinstance(child, Text) and trim(child.data)) or (isinstance(child, Element) and _tag(child) != "sup")
            for child in parent.child_nodes
            if child is not current
        ):
            break
        current = parent
        parent = parent.parent_element
    return current


def _create_footnote_item(number: int, content: Element, refs: list[str]) -> Element:
    doc = content.owner_document
    item = doc.create_element("li")
    item.class_name = "footnote"
    item.id = f"fn:{number}"

    children = content.children
    tags = {_tag(c) for c in children}
    if tags.isdisjoint(BLOCK_LEVEL_ELEMENTS):
        paragraph = doc.create_element("p")
        transfer_content(content, paragraph)
        _remove_backrefs(paragraph)
        item.append_child(paragraph)
    else:
        for child in children:
            if _is_backref_link(child):
                continue
            if _tag(child) == "p":
                if not _text(child) and child.query_selector("img, br") is None:
                    continue
                copy = doc.create_element("p")
                transfer_content(child, copy)
            else:
                copy = child.clone_node(True)
            _remove_backrefs(copy)
            item.append_child(copy)

    last_paragraph = item.query_selector("p:last-of-type") or item
    for index, ref_id in enumerate(refs):
        backlink = doc.create_element("a")
        backlink.set_attribute("href", f"#{ref_id}")
        backlink.set_attribute("title", "return to article")
        backlink.class_name = "footnote-backref"
        backlink.text_content = "↩ " if index < len(refs) - 1 else "↩"
        last_paragraph.append_child(backlink)
    return item


class _FootnoteHandler:
    def __init__(self, doc: Document):
        self.doc = doc
        self.pending_removals: list[Element] = []
        # References that already point at a collected footnote. Matching must skip them.
        self.created_refs: set[Element] = set()

    def create_reference(self, number: int, ref_id: str) -> Element:
        sup = self.doc.create_element("sup")
        self.created_refs.add(sup)
        sup.id = ref_id
        link = self.doc.create_element("a")
        link.set_attribute("href", f"#fn:{number}")
        link.text_content = str(number)
        sup.append_child(link)
        return sup

    def add_reference(self, number: int, footnote: _Footnote) -> Element:
        """Create the next reference to ``footnote`` and record it."""
        ref_id = _make_ref_id(number, len(footnote.refs))
        footnote.refs.append(ref_id)
        return self.create_reference(number, ref_id)

    # Footnote lists

    def collect_footnotes(self, element: Element) -> _Footnotes:
        state = _CollectState()
        for footnote_list in element.query_selector_all(FOOTNOTE_LIST_SELECTORS):
            self.collect_list(element, footnote_list, state)

        for fallback in (
            self.try_data_type_footnotes,
            self.try_generic_id_detection,
            self.try_word_export,
            self.try_google_docs,
            self.try_labeled_section,
            self.try_loose_footnotes,
            self.try_class_footnote,
            self.try_br_separated_footnotes,
        ):
            if state.count > 1:
                break
            fallback(element, state)
        return state.footnotes

    def collect_list(self, element: Element, footnote_list: Element, state: _CollectState) -> None:
        # Wikidot
        if footnote_list.matches("div.footnotes-footer"):
            for div in footnote_list.query_selector_all("div.footnote-footer"):
                match = _WIKIDOT_ID.match(div.id)
                if not match:
                    continue
                clone = div.clone_node(True)
                back_link = clone.query_selector("a")
                if back_link is not None:
                    back_link.remove()
                html = trim(_LEADING_DOT.replace(clone.inner_html, ""))
                state.add(match[1], _wrap(parse_html(self.doc, html)))
            return

        # pulldown-cmark, mdBook and Zola. The next branch handles definitions with a wrapper.
        parent = footnote_list.parent_element
        if footnote_list.matches("div.footnote-definition") and not (
            parent is not None and parent.matches("div.footnote-definitions")
        ):
            clone = footnote_list.clone_node(True)
            label = clone.query_selector("sup.footnote-definition-label")
            if label is not None:
                label.remove()
            state.add(footnote_list.id.lower(), clone)
            return

        # Hugo and org-mode: <sup id="footnote-N">…</sup><div class="footnote-body">…</div>
        if footnote_list.matches("div.footnote-definitions"):
            for definition in footnote_list.query_selector_all("div.footnote-definition"):
                sup = definition.query_selector("sup[id]")
                body = definition.query_selector(".footnote-body")
                if sup is not None and body is not None:
                    state.add(sup.id.lower(), body.clone_node(True))
            if parent is not None and parent is not element and _has_class(parent, "footnotes"):
                self.pending_removals.append(parent)
            return

        # Easy Footnotes for WordPress. The id is on a span in the item.
        if footnote_list.matches("ol.easy-footnotes-wrapper"):
            id_selector = 'span[id^="easy-footnote-bottom-"]'
            for li in footnote_list.query_selector_all("li.easy-footnote-single"):
                id_span = li.query_selector(id_selector)
                if id_span is None:
                    continue
                clone = li.clone_node(True)
                for selector in (id_selector, "a.easy-footnote-to-top"):
                    extra = clone.query_selector(selector)
                    if extra is not None:
                        extra.remove()
                state.add(id_span.id.lower(), clone)
            self.pending_removals.extend(element.query_selector_all("span.easy-footnote-margin-adjust"))
            return

        # GNU Texinfo: <h5 class="footnote-body-heading"><a id="FOOTn" href="#DOCFn">(n)</a></h5>,
        # then the body. Inline markers link to the id of the anchor in the heading.
        if footnote_list.matches("div.footnotes-segment"):
            for heading in footnote_list.query_selector_all("h5.footnote-body-heading"):
                anchor = heading.query_selector("a[id]")
                if anchor is None or not anchor.id:
                    continue
                content = self.doc.create_element("div")
                sibling = heading.next_element_sibling
                while sibling is not None and not (
                    _tag(sibling) == "h5" and _has_class(sibling, "footnote-body-heading")
                ):
                    if _text(sibling) or sibling.query_selector("img, br") is not None:
                        content.append_child(sibling.clone_node(True))
                    sibling = sibling.next_element_sibling
                state.add(anchor.id.lower(), content)
            self.pending_removals.append(footnote_list)
            return

        # Substack has one div for each footnote, without a parent
        if footnote_list.matches('div.footnote[data-component-name="FootnoteToDOM"]'):
            anchor = footnote_list.query_selector("a.footnote-number")
            body = footnote_list.query_selector(".footnote-content")
            if anchor is not None and body is not None:
                state.add(anchor.id.replace("footnote-", "", 1).lower(), body)
            return

        for li in footnote_list.query_selector_all('li, div[role="listitem"]'):
            state.add(*_list_item_id_and_content(li))

    def try_data_type_footnotes(self, element: Element, state: _CollectState) -> None:
        """O'Reilly HTMLBook: ``<p data-type="footnote" id="…"><sup><a href="#…">1</a></sup> …</p>``."""
        for definition in element.query_selector_all('p[data-type="footnote"][id]'):
            if not definition.id:
                continue
            clone = definition.clone_node(True)
            marker = clone.first_element_child
            if marker is not None and _tag(marker) == "sup" and marker.query_selector('a[href*="#"]') is not None:
                marker.remove()
                _trim_leading_whitespace(clone)
            state.add(definition.id.lower(), _wrap(clone))
            self.pending_removals.append(definition)

    def try_generic_id_detection(self, element: Element, state: _CollectState) -> None:
        """Find a container whose elements are the targets of links with numeric text."""
        candidate_refs: dict[str, list[Element]] = {}
        for a in element.query_selector_all('a[href*="#"]'):
            fragment = _href_fragment(a)
            if fragment and _FOOTNOTE_MARKER.test(_text(a)):
                candidate_refs.setdefault(fragment, []).append(a)
        if len(candidate_refs) < 2:
            return

        by_container = _footnotes_by_container(element, candidate_refs)
        best_container = None
        definitions: dict[str, Element] = {}
        for container in element.query_selector_all("div, section, aside, footer, ol, ul"):
            found = by_container.get(container, {})
            if len(found) >= max(2, len(definitions)):
                best_container, definitions = container, found
        if best_container is None:
            return

        # Links in the container are back-links. Most of the others must point into it, or they
        # are cross-references to equations or theorems.
        external = [
            fragment
            for fragment, anchors in candidate_refs.items()
            if not any(best_container.contains(a) for a in anchors)
        ]
        matching = sum(fragment in definitions for fragment in external)
        # Upstream collects the definitions even if this check fails, but then keeps the container.
        if matching >= max(2, math.ceil(len(external) * 0.75)):
            self.pending_removals.append(best_container)

        for id_, el in definitions.items():
            clone = el.clone_node(True)
            id_anchor = next((a for a in clone.query_selector_all("a[id]") if a.id == id_), None)
            if id_anchor is not None and (not _text(id_anchor) or _ID_ANCHOR_TEXT.test(_text(id_anchor))):
                id_anchor.remove()
            # Project Gutenberg
            named_anchor = clone.query_selector("a[name]")
            if named_anchor is not None and (named_anchor.get_attribute("name") or "").lower() == id_:
                named_anchor.remove()
            first = clone.first_child
            if isinstance(first, Text):
                first.data = _LEADING_SPACE.replace(_LEADING_NUMBER.replace(first.data, ""), "")

            content = self.doc.create_element("div")
            if _tag(clone) == "li":
                transfer_content(clone, content)
            else:
                content.append_child(clone)
            sibling = el.next_element_sibling
            while sibling is not None and not sibling.id and _child_anchor_id(sibling) not in candidate_refs:
                content.append_child(sibling.clone_node(True))
                sibling = sibling.next_element_sibling
            state.add(id_, content)

    def try_word_export(self, element: Element, state: _CollectState) -> None:
        """Microsoft Word: references link to ``#_ftnN``. Definitions link back to ``#_ftnrefN`` and have no id."""
        backrefs = element.query_selector_all('a[href*="#_ftnref"]')
        if len(backrefs) < 2:
            return
        pairs = [(int(m[1]), a) for a in backrefs if (m := _WORD_BACKREF.match(_href_fragment(a)))]
        for number, anchor in sorted(pairs, key=lambda pair: pair[0]):
            original_id = f"_ftn{number}"
            if original_id in state.processed_ids:
                continue
            container = anchor.parent_element
            while container is not None and container is not element and _tag(container) not in ("p", "div", "li"):
                container = container.parent_element
            if container is None or container is element:
                continue

            clone = container.clone_node(True)
            backref = clone.query_selector('a[href*="_ftnref"]')
            if backref is not None:
                (backref.closest("sup") or backref).remove()
            state.add(original_id, _wrap(clone), number)
            self.pending_removals.append(container)

    def try_google_docs(self, element: Element, state: _CollectState) -> None:
        pairs = [
            (int(m[1]), p) for p in element.query_selector_all('p[id^="ftnt"]') if (m := _GOOGLE_DOCS_ID.match(p.id))
        ]
        if len(pairs) < 2:
            return
        pairs.sort(key=lambda pair: pair[0])

        def wrapper(p: Element) -> Element | None:
            parent = p.parent_element
            return parent if parent is not None and parent is not element and _tag(parent) == "div" else None

        for number, p in pairs:
            original_id = f"ftnt{number}"
            if original_id in state.processed_ids:
                continue
            clone = p.clone_node(True)
            backref = clone.query_selector('a[href*="#ftnt_ref"]')
            if backref is not None:
                backref.remove()
            state.add(original_id, _wrap(clone), number)
            self.pending_removals.append(p)
            parent = wrapper(p)
            if parent is not None and len(parent.children) == 1:
                self.pending_removals.append(parent)

        first = pairs[0][1]
        prev = (wrapper(first) or first).previous_element_sibling
        if prev is not None and _is_section_heading(prev):
            self.pending_removals.append(prev)

    def try_labeled_section(self, element: Element, state: _CollectState) -> None:
        """A container named "footnote", such as ``PostDetail__x__footnotes``, with a heading that says so."""
        for container in element.query_selector_all("div, section, aside"):
            if not _FOOTNOTE_NAME.test(container.class_name) and not _FOOTNOTE_NAME.test(container.id):
                continue
            heading = container.query_selector("h1, h2, h3, h4, h5, h6")
            if heading is None or not FOOTNOTE_SECTION_RE.test(_text(heading)):
                continue
            if self.collect_section_paragraphs(container, state) or self.collect_section_list(container, state):
                self.pending_removals.append(container)
                break

    def collect_section_paragraphs(self, container: Element, state: _CollectState) -> bool:
        paragraphs = _numbered(container.query_selector_all("p"))
        numbered = {p for _, p in paragraphs}
        for number, p in paragraphs:
            content = _strip_marker_and_wrap(p)
            sibling = p.next_element_sibling
            while sibling is not None and sibling not in numbered:
                if _text(sibling):
                    content.append_child(sibling.clone_node(True))
                self.pending_removals.append(sibling)
                sibling = sibling.next_element_sibling
            state.add(str(number), content)
            self.pending_removals.append(p)
        return bool(paragraphs)

    def collect_section_list(self, container: Element, state: _CollectState) -> bool:
        ordered_list = container.query_selector("ol")
        if ordered_list is None:
            return False
        items = [el for el in ordered_list.children if _tag(el) == "li"]
        for index, li in enumerate(items, 1):
            state.add(li.id.lower() or str(index), li.clone_node(True))
        return bool(items)

    def try_loose_footnotes(self, element: Element, state: _CollectState) -> None:
        """Numbered paragraphs that plain ``<sup>N</sup>`` references point at."""
        found = _find_loose_footnote_paragraphs(element)
        if found is None:
            return
        paragraphs, to_remove = found
        removable = set(to_remove)
        for i, (number, p) in enumerate(paragraphs):
            next_definition = paragraphs[i + 1][1] if i + 1 < len(paragraphs) else None
            content = _strip_marker_and_wrap(p)
            sibling = p.next_element_sibling
            while sibling is not None and sibling is not next_definition and sibling in removable:
                content.append_child(sibling.clone_node(True))
                sibling = sibling.next_element_sibling
            state.add(str(number), content)
        self.pending_removals.extend(to_remove)

    def try_class_footnote(self, element: Element, state: _CollectState) -> None:
        """``<p class="footnote"><sup>N</sup>…</p>``. The class is enough to accept a single footnote."""
        for number, p in _numbered(element.query_selector_all("p.footnote")):
            state.add(str(number), _strip_marker_and_wrap(p))
            self.pending_removals.append(p)

    def try_br_separated_footnotes(self, element: Element, state: _CollectState) -> None:
        """Definitions in one block: ``<p><a name="one"><sup>1</sup></a> …<br><br><a name="two">…</p>``."""
        linked = {
            _href_fragment(a)
            for a in element.query_selector_all('a[href^="#"]')
            if _FOOTNOTE_MARKER.test(_text(a)) and _href_fragment(a)
        }
        if len(linked) < 2:
            return
        for block in element.query_selector_all("p, div"):
            if block.query_selector("br") is None:
                continue
            definitions: list[tuple[str, list[Node]]] = []
            for nodes in _split_on_breaks(block):
                anchor = _leading_anchor(nodes)
                if anchor is None:
                    continue
                id_ = (anchor.get_attribute("name") or anchor.id).lower()
                if id_ in linked:
                    definitions.append((id_, [n for n in nodes if n is not anchor]))
            if len(definitions) < 2:
                continue

            for id_, nodes in definitions:
                content = self.doc.create_element("div")
                content.append(*(n.clone_node(True) for n in nodes))
                _remove_backrefs(content)
                _trim_leading_whitespace(content)
                state.add(id_, content)
            self.pending_removals.append(block)
            prev = block.previous_element_sibling
            if prev is not None and _tag(prev) == "hr":
                self.pending_removals.append(prev)
            return

    # Sidenotes and asides

    def collect_inline_sidenotes(self, element: Element) -> _Footnotes:
        """Sidenotes in the text, as in Tufte CSS."""
        footnotes: _Footnotes = {}
        containers = element.query_selector_all(
            "span.footnote-container, span.sidenote-container, span.inline-footnote"
        )
        if not containers:
            labels = element.query_selector_all("label.footref")
            if labels:
                return self.collect_org_mode_sidenotes(element, labels)
            # These repeat the footnote list
            for sidenote in element.query_selector_all("span.sidenote"):
                sidenote.remove()
            return footnotes

        for container in containers:
            content = container.query_selector("span.footnote, span.sidenote, span.footnoteContent")
            if content is None:
                continue
            number = len(footnotes) + 1
            footnotes[number] = _Footnote(content.clone_node(True), str(number))
            container.replace_with(self.add_reference(number, footnotes[number]))
        return footnotes

    def collect_org_mode_sidenotes(self, element: Element, labels: list[Element]) -> _Footnotes:
        """``label.footref``, an optional ``input.footref-toggle``, then ``span.sidenote``."""
        footnotes: _Footnotes = {}
        for label in labels:
            toggle = None
            sidenote = label.next_element_sibling
            if sidenote is not None and sidenote.tag_name == "INPUT" and _has_class(sidenote, "footref-toggle"):
                toggle, sidenote = sidenote, sidenote.next_element_sibling
            if sidenote is None or sidenote.tag_name != "SPAN" or not _has_class(sidenote, "sidenote"):
                continue

            content = sidenote.clone_node(True)
            first = content.first_child
            if isinstance(first, Element) and first.matches("sup"):
                first.remove()
            number = len(footnotes) + 1
            footnotes[number] = _Footnote(content, str(number))
            reference = self.add_reference(number, footnotes[number])
            if toggle is not None:
                toggle.remove()
            sidenote.remove()
            label.replace_with(reference)

        # The footer repeats the sidenotes
        for footer in element.query_selector_all("footer"):
            if footer.query_selector(".footdef") is not None:
                footer.remove()
        return footnotes

    def collect_sidenotes_column(self, element: Element) -> _Footnotes:
        columns = element.query_selector_all(".sidenotes-column")
        # The column is often next to the article, or next to one of its ancestors
        ancestor = element.parent_element
        for _ in range(3):
            if columns or ancestor is None:
                break
            columns = [c for c in ancestor.children if _has_class(c, "sidenotes-column")]
            ancestor = ancestor.parent_element

        footnotes: _Footnotes = {}
        count = 1
        for column in columns:
            for sidenote in column.query_selector_all(".sidenote[id]"):
                if not sidenote.id:
                    continue
                id_span = sidenote.query_selector(".sidenote__id")
                digits = _NON_DIGITS.replace(id_span.text_content, "") if id_span is not None else ""
                content = self.doc.create_element("div")
                for node in sidenote.child_nodes:
                    if isinstance(node, Element) and any(
                        _has_class(node, name) for name in ("sidenote__id", "sidenote__label", "sn-backref")
                    ):
                        continue
                    content.append_child(node.clone_node(True))
                _remove_backrefs(content)
                footnotes[int(digits) if digits else count] = _Footnote(content, sidenote.id.lower())
                count += 1
            column.remove()
        return footnotes

    def collect_aside_footnotes(self, element: Element) -> _Footnotes:
        """``<aside><ol start="N">``, one aside for each footnote."""
        footnotes: _Footnotes = {}
        for ordered_list in element.query_selector_all("aside > ol[start]"):
            number = parse_int(ordered_list.get_attribute("start"))
            items = ordered_list.query_selector_all("li")
            if number is None or number < 1 or not items:
                continue
            content = self.doc.create_element("div")
            if len(items) == 1:
                transfer_content(items[0].clone_node(True), content)
            else:
                for li in items:
                    p = self.doc.create_element("p")
                    transfer_content(li.clone_node(True), p)
                    content.append_child(p)
            footnotes[number] = _Footnote(content, str(number))
            aside = ordered_list.parent_element
            assert aside is not None
            aside.remove()
        return footnotes

    def collect_hidden_aside_footnotes(self, element: Element, first_number: int) -> _Footnotes:
        """``<span data-definition="id">`` with a hidden ``<aside id="id">``."""
        footnotes: _Footnotes = {}
        refs = element.query_selector_all("span[data-definition]")
        if not refs:
            return footnotes
        asides = {aside.id: aside for aside in element.query_selector_all("aside[id]")}
        for ref in refs:
            definition_id = ref.get_attribute("data-definition")
            aside = asides.get(definition_id) if definition_id else None
            if not definition_id or aside is None:
                continue
            content = self.doc.create_element("div")
            transfer_content(aside, content)
            aside.remove()
            number = first_number + len(footnotes)
            footnotes[number] = _Footnote(content, definition_id.lower())
            ref.replace_with(self.add_reference(number, footnotes[number]))
        return footnotes

    def collect_latexml_footnotes(self, element: Element, footnotes: _Footnotes) -> None:
        """arXiv: replace each hidden ``span.ltx_note_outer`` with a reference to its body."""
        # A repeated \footnotemark gets its own id, so match repeats by mark and text.
        seen: dict[str, int] = {}
        for note in element.query_selector_all("span.ltx_note.ltx_role_footnote"):
            source = note.query_selector(".ltx_note_content")
            if source is None:
                continue
            content = source.clone_node(True)
            for label in content.query_selector_all(".ltx_note_mark, .ltx_tag_note"):
                label.remove()
            _trim_leading_whitespace(content)

            mark = note.query_selector(".ltx_note_mark")
            key = f"{_text(mark) if mark is not None else ''}\n{_text(content)}"
            number = seen.get(key)
            if number is None:
                number = seen[key] = _next_footnote_number(footnotes)
                footnotes[number] = _Footnote(content, note.id)
            note.replace_with(self.add_reference(number, footnotes[number]))

    # Inline references

    def match_inline_references(self, element: Element, footnotes: _Footnotes) -> dict[Element, list[tuple[int, str]]]:
        """Replace the references with a known style, except those in a ``<sup>``.

        A ``<sup>`` can hold several. Returns the number and id of each reference in it.
        """
        sup_groups: dict[Element, list[tuple[int, str]]] = {}
        by_original_id = {data.original_id.lower(): (number, data) for number, data in _entries(footnotes)}

        for el in element.query_selector_all(FOOTNOTE_INLINE_REFERENCES):
            if el.parent_node is None or el.closest("sup") in self.created_refs or not _text(el):
                continue

            # arXiv can put several citations in one element, such as [35, 2, 5]
            if el.matches("cite.ltx_cite"):
                nodes: list[Node | str] = []
                for link in el.query_selector_all("a"):
                    match = _ARXIV_BIB.match((link.get_attribute("href") or "").rsplit("/", 1)[-1])
                    entry = by_original_id.get(match[1]) if match else None
                    if entry is not None:
                        nodes += [" ", self.add_reference(*entry)] if nodes else [self.add_reference(*entry)]
                if nodes:
                    _find_outer_footnote_container(el).replace_with(*nodes)
                continue

            entry = by_original_id.get(_inline_ref_id(el).lower())
            if entry is None:
                continue
            number, footnote = entry
            container = _find_outer_footnote_container(el)
            if _tag(container) != "sup":
                _replace_container_preserving_text(container, self.add_reference(number, footnote))
                continue
            # A <sup> and the link in it can both match
            group = sup_groups.setdefault(container, [])
            if all(number != other for other, _ in group):
                ref_id = _make_ref_id(number, len(footnote.refs))
                footnote.refs.append(ref_id)
                group.append((number, ref_id))
        return sup_groups

    def match_remaining_references(self, element: Element, footnotes: _Footnotes) -> None:
        """Match footnotes without a reference by link target, then by number."""
        unmatched = [(number, data) for number, data in _entries(footnotes) if not data.refs]
        if not unmatched:
            return
        by_id = {data.original_id: (number, data) for number, data in unmatched}
        by_number = {str(number): (number, data) for number, data in unmatched}

        def assign(el: Element, entry: tuple[int, _Footnote]) -> None:
            reference = self.add_reference(*entry)
            _replace_container_preserving_text(_find_outer_footnote_container(el), reference)

        for link in element.query_selector_all('a[href*="#"]'):
            entry = by_id.get(_href_fragment(link))
            if (
                entry is not None
                and link.parent_node is not None
                and _FOOTNOTE_MARKER.test(_text(link))
                and link.closest('[id^="fnref:"]') is None
                and link.closest("#footnotes") is None
                and not any(removal.contains(link) for removal in self.pending_removals)
            ):
                assign(link, entry)

        if all(data.refs for data in footnotes.values()):
            return
        for el in element.query_selector_all("sup, span.footnote-ref"):
            if el.parent_node is None or el.id.startswith("fnref:") or el.closest("#footnotes") is not None:
                continue
            match = _FOOTNOTE_MARKER.match(_text(el))
            entry = (by_number.get(match[1]) or by_id.get(match[1])) if match else None
            if entry is not None and not entry[1].refs:
                assign(el, entry)

    def standardize_footnotes(self, element: Element) -> None:
        sidenotes = self.collect_inline_sidenotes(element)
        footnotes = self.collect_hidden_aside_footnotes(element, _next_footnote_number(sidenotes))
        _merge_footnotes(footnotes, self.collect_footnotes(element), sidenotes)
        _merge_footnotes(footnotes, self.collect_sidenotes_column(element), sidenotes)
        _merge_footnotes(footnotes, self.collect_aside_footnotes(element), sidenotes)

        sup_groups = self.match_inline_references(element, footnotes)
        self.match_remaining_references(element, footnotes)
        for container, refs in sup_groups.items():
            container.replace_with(*(self.create_reference(number, ref_id) for number, ref_id in refs))

        all_footnotes = {**sidenotes, **footnotes}
        self.collect_latexml_footnotes(element, all_footnotes)
        ordered_list = self.doc.create_element("ol")
        for number, data in _entries(all_footnotes):
            ordered_list.append_child(_create_footnote_item(number, data.content, data.refs))

        for el in [*element.query_selector_all(FOOTNOTE_LIST_SELECTORS), *self.pending_removals]:
            el.remove()
        remove_orphaned_dividers(element)

        if ordered_list.first_child is not None:
            new_list = self.doc.create_element("div")
            new_list.id = "footnotes"
            new_list.append_child(ordered_list)
            element.append_child(new_list)


def standardize_footnotes(element: Element) -> None:
    """Move all footnotes to one ``<div id="footnotes">`` list, and link their references to it."""
    if element.owner_document is not None:
        _FootnoteHandler(element.owner_document).standardize_footnotes(element)
