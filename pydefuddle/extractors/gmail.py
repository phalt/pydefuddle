"""Port of upstream ``src/extractors/gmail.ts``."""

from dataclasses import dataclass

from pydefuddle._date import parse_date
from pydefuddle._js import js_re, trim
from pydefuddle.constants import INLINE_ELEMENTS
from pydefuddle.dom import Element, Node
from pydefuddle.extractors._base import BaseExtractor, ExtractorResult
from pydefuddle.extractors._comments import CommentData, build_comment_tree

_TITLE_SUFFIX = js_re(r"/ - [^-]+ - Gmail$/")
_QUOTED_LINE = js_re(r"/^\s*>/")

# Everything that is not message text. The removal pipeline never sees extractor output, so this
# is the only chance to strip any of it.
_REMOVE_SELECTORS = ", ".join(
    [
        # Quoted history. Every message is rendered separately, so quotes are duplicates. Matched
        # structurally because the attribution line ("On … wrote:") is localized.
        ".gmail_quote",
        ".gmail_attr",
        ".gmail_extra",
        'blockquote[type="cite"]',
        ".moz-cite-prefix",
        'blockquote[style*="border-left"]',
        ".yahoo_quoted",
        # Gmail UI widgets, injected inside the body and so surviving the .a3s boundary.
        ".a6S",
        ".adL",
        ".h5",
        ".adm",
        ".ajR",
        ".ajT",
        ".h4",
        ".yj6qo",
    ]
)
_MEDIA_SELECTOR = "img, picture, video, audio, iframe, svg, canvas, object, embed"
# Tags that wrap part of a visual line, so line splitting has to see through them. Extends the
# shared set with the legacy and replaced-element tags that sender HTML still uses.
_INLINE_TAGS = INLINE_ELEMENTS | {
    "bdi",
    "bdo",
    "big",
    "img",
    "kbd",
    "label",
    "s",
    "samp",
    "strike",
    "tt",
    "var",
    "wbr",
}


@dataclass
class _EmailMessage:
    author: str
    email: str
    # The locale datetime of the .g3 title, such as "May 13, 2026, 11:02 PM".
    date: str
    # The message body, with the quoted history removed.
    content: str


# Gmail's class names are obfuscated but stable, and the same in every UI locale (.adn.ads message
# row, h2.hP subject, .gD sender, .g3 date, .a3s body). Match on them, never on visible text.
class GmailExtractor(BaseExtractor):
    def can_extract(self) -> bool:
        return self.document.query_selector(".adn.ads") is not None

    def extract(self) -> ExtractorResult:
        messages = self._messages()
        rows = messages[:1] if self.options.include_replies is False else messages

        # An email thread is linear, so every message is a top-level comment.
        comments = build_comment_tree(
            [CommentData(author=m.author, date=m.date, content=m.content, depth=0) for m in rows]
        )
        # Not build_content_html(): a thread is comments only, so its post block and "Comments"
        # heading would come out empty.
        content_html = f'<article data-defuddle><div class="gmail comments">{comments}</div></article>'

        first = messages[0] if messages else None
        return ExtractorResult(
            content_html=content_html,
            variables={
                "title": self._subject(),
                "author": first.author if first is not None else "",
                "site": "Gmail",
                "published": _iso_date(first.date) if first is not None else "",
                "description": (
                    f"Gmail thread from {first.author} with {len(messages)} messages"
                    if first is not None and first.author
                    else f"Gmail thread with {len(messages)} messages"
                ),
            },
        )

    def _messages(self) -> list[_EmailMessage]:
        messages = []
        for row in self.document.query_selector_all(".adn.ads"):
            sender = row.query_selector(".gD")
            author = "Unknown"
            email = ""
            if sender is not None:
                author = trim(sender.get_attribute("name") or "") or trim(sender.text_content) or "Unknown"
                email = trim(sender.get_attribute("email") or "")
            content = _message_body(row)
            if not content:
                continue
            messages.append(_EmailMessage(author, email, _date(row), content))
        return messages

    def _subject(self) -> str:
        subject = self.document.query_selector("h2.hP")
        if subject is not None and (text := trim(subject.text_content)):
            return text
        # Fall back to the document title: "<subject> - <account> - Gmail".
        return trim(_TITLE_SUFFIX.replace(trim(self.document.title), "")) or "Gmail thread"


def _date(row: Element) -> str:
    date_el = row.query_selector(".g3")
    if date_el is None:
        return ""
    return trim(date_el.get_attribute("title") or "") or trim(date_el.text_content)


def _iso_date(date: str) -> str:
    """The local calendar parts, not ``toISOString()``.

    The title carries no timezone, so it parses as local time, and converting to UTC rolls an
    evening timestamp into the next day west of Greenwich. A locale-formatted title that fails to
    parse gives "" rather than a wrong date.
    """
    if not date:
        return ""
    parsed = parse_date(date)
    if parsed is None:
        return ""
    local = parsed.astimezone()
    return f"{local.year}-{local.month:02d}-{local.day:02d}"


def _message_body(row: Element) -> str:
    body = row.query_selector(".a3s")
    if body is None:
        return ""
    # Clone so the quoted history and the chrome go without changing the live page.
    clone = body.clone_node(True)
    assert isinstance(clone, Element)
    for el in clone.query_selector_all(_REMOVE_SELECTORS):
        el.remove()
    _strip_plain_text_quotes(clone)
    _trim_trailing_blanks(clone)
    return trim(clone.inner_html)


def _is_blank(node: Node) -> bool:
    if not isinstance(node, Element):
        return not trim(node.text_content)
    if trim(node.text_content):
        return False
    # Textless, but media still counts as content. query_selector only sees descendants, so the
    # element itself has to be tested separately.
    return not (node.matches(_MEDIA_SELECTOR) or node.query_selector(_MEDIA_SELECTOR) is not None)


def _trim_trailing_blanks(el: Element) -> None:
    """Removing quotes and chrome strands the ``<br>`` run that separated them from the message.

    Only the trailing edge goes: blank lines between paragraphs are the message's own spacing.
    """
    while el.last_child is not None and _is_blank(el.last_child):
        el.remove_child(el.last_child)
    # The survivor holds text or media, but its own trailing edge still needs it.
    last = el.last_child
    if isinstance(last, Element):
        _trim_trailing_blanks(last)


def _strip_plain_text_quotes(root: Element) -> None:
    """Drop every "> " line.

    Plain-text messages (Apple Mail, most phone clients) quote with literal "> " lines and no
    wrapper for ``_REMOVE_SELECTORS`` to match, and Gmail collapses only the tail of them. The
    quoting is a plain-text convention, not a localized string.
    """
    # One line can span several nodes (a quoted line with an autolinked address is text, <a>,
    # text), so collect whole runs and test their combined text. The terminating <br> joins its
    # run so a dropped line takes its break with it.
    lines: list[list[Node]] = []
    line: list[Node] = []

    def end_line() -> None:
        nonlocal line
        lines.append(line)
        line = []

    # Which wrappers to descend into, in one upward sweep from each <br>. Asking each wrapper for
    # a <br> instead rescans its subtree, twice on a hit.
    splits_lines: set[Node] = set()
    for br in root.query_selector_all("br"):
        parent = br.parent_node
        while parent is not None and parent is not root and parent not in splits_lines:
            splits_lines.add(parent)
            parent = parent.parent_node

    def walk(parent: Element) -> None:
        for node in list(parent.child_nodes):
            if not isinstance(node, Element):
                line.append(node)
                continue
            tag = node.tag_name.lower()
            if tag == "br":
                line.append(node)
                end_line()
            elif tag in _INLINE_TAGS:
                # An inline wrapper with no <br> belongs to the current line whole.
                if node in splits_lines:
                    walk(node)
                else:
                    line.append(node)
            else:
                # A block child both ends the enclosing line and starts fresh.
                end_line()
                walk(node)
                end_line()

    walk(root)
    end_line()

    # Mutate only after the walk so removals cannot disturb the traversal.
    for nodes in lines:
        if not _QUOTED_LINE.test("".join(node.text_content for node in nodes)):
            continue
        for node in nodes:
            if node.parent_node is not None:
                node.parent_node.remove_child(node)
