"""Port of upstream ``src/extractors/chatgpt.ts``."""

import logging
import re
from typing import Any

from pydefuddle._js import decode_uri_component, js_re, slice_utf16, trim
from pydefuddle._url import parse_url
from pydefuddle.dom import Document, Element
from pydefuddle.extractors._base import ExtractorOptions
from pydefuddle.extractors._conversation import (
    ConversationExtractor,
    ConversationMessage,
    ConversationMetadata,
    Footnote,
)
from pydefuddle.utils.dom import escape_html, parse_html

logger = logging.getLogger("pydefuddle")

_TURN_SELECTOR = '[data-testid^="conversation-turn-"]'
_AUTHOR_SELECTOR = "h4.sr-only, h5.sr-only, h6.sr-only"
_CONTENT_SELECTOR = ".markdown, .whitespace-pre-wrap"

_TRAILING_COLON = js_re(r"/:\s*$/")
_ZERO_WIDTH_SPACE = js_re(r"/\u200B/g")
_EMPTY_PARAGRAPH = js_re(r"/<p[^>]*>\s*<\/p>/g")
_WWW_PREFIX = js_re(r"/^www\./")
_ESCAPED_COMMA = js_re(r"/%2C/g")
# A span holding a citation link, replaced whole, with the ZeroWidthSpace that can precede it.
_CITATION = js_re(
    r"""/(&ZeroWidthSpace;)?(<span[^>]*?>\s*(?:<span[^>]*?>\s*)*<a(?=[^>]*?href="([^"]+)")"""
    r"""(?=[^>]*?target="_blank")(?=[^>]*?rel="noopener")[^>]*?>[\s\S]*?<\/a>\s*(?:<\/span>\s*)+)/gi"""
)


class ChatGPTExtractor(ConversationExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self.turns = document.query_selector_all(_TURN_SELECTOR)
        self.footnotes: list[Footnote] = []
        self._cached_messages: list[ConversationMessage] | None = None

    def can_extract(self) -> bool:
        return len(self.turns) > 0

    def extract_messages(self) -> list[ConversationMessage]:
        if self._cached_messages is not None:
            return self._cached_messages

        messages: list[ConversationMessage] = []
        self.footnotes = []

        for turn in self.turns:
            # The localized author text comes from the screen-reader heading.
            author_element = turn.query_selector(_AUTHOR_SELECTOR)
            author = (
                _TRAILING_COLON.replace(trim(author_element.text_content), "") if author_element is not None else ""
            )

            # ChatGPT can split one assistant turn into several message elements.
            message_els = [
                el for el in turn.query_selector_all("[data-message-author-role]") if el.closest(_TURN_SELECTOR) is turn
            ]
            role = _attr(message_els[0], "data-message-author-role") if message_els else ""

            # An assistant turn can have content before and after the Thought section, so merge
            # every content fragment of the turn.
            parts = []
            for el in message_els:
                content_elements = _content_elements(el)
                parts += [content.inner_html for content in content_elements] or [el.inner_html]

            content = "\n".join(parts or [turn.inner_html])
            content = _ZERO_WIDTH_SPACE.replace(content, "")

            container = self.document.create_element("div")
            container.append_child(parse_html(self.document, content))
            for heading in container.query_selector_all(_AUTHOR_SELECTOR):
                heading.remove()
            content = container.inner_html

            content = _CITATION.replace(content, self._footnote_reference)

            cleanup = self.document.create_element("div")
            cleanup.append_child(parse_html(self.document, content))
            for el in cleanup.query_selector_all('span[data-state="closed"]'):
                el.remove()
            content = _EMPTY_PARAGRAPH.replace(cleanup.inner_html, "")

            messages.append(
                ConversationMessage(author=author, content=trim(content), metadata={"role": role or "unknown"})
            )

        self._cached_messages = messages
        return messages

    def _footnote_reference(self, m: re.Match[str]) -> str:
        url = m[3]
        domain = ""
        fragment = ""
        try:
            domain = _WWW_PREFIX.replace(parse_url(url).hostname or "", "")
            # The text fragment of the URL, if it carries one.
            hash_parts = url.split("#:~:text=")
            if len(hash_parts) > 1:
                fragment = _ESCAPED_COMMA.replace(decode_uri_component(hash_parts[1]), ",")
                parts = fragment.split(",")
                if len(parts) > 1 and trim(parts[0]):
                    fragment = f" — {trim(parts[0])}..."
                elif trim(parts[0]):
                    fragment = f" — {trim(fragment)}"
                else:
                    fragment = ""
        except ValueError:
            logger.error("Failed to parse URL: %s", url, exc_info=True)
            domain = url

        number = next((i for i, note in enumerate(self.footnotes, 1) if note.url == url), None)
        if number is None:
            self.footnotes.append(
                Footnote(
                    url=url,
                    text=f'<a href="{escape_html(url)}">{escape_html(domain)}</a>{escape_html(fragment)}',
                )
            )
            number = len(self.footnotes)
        return f'<sup id="fnref:{number}"><a href="#fn:{number}">{number}</a></sup>'

    def get_footnotes(self) -> list[Footnote]:
        return self.footnotes

    def get_metadata(self) -> ConversationMetadata:
        messages = self.extract_messages()
        return ConversationMetadata(
            title=self._title(),
            site="ChatGPT",
            description=f"ChatGPT conversation with {len(messages)} messages",
        )

    def _title(self) -> str:
        page_title = trim(self.document.title)
        if page_title and page_title != "ChatGPT":
            return page_title
        # Fall back to the first user message.
        first_turn = self.turns[0].query_selector(".text-message") if self.turns else None
        if first_turn is not None:
            return slice_utf16(first_turn.text_content, 50, "...")
        return "ChatGPT Conversation"


def _attr(el: Element, name: str) -> str:
    return el.get_attribute(name) or ""


def _content_elements(message_el: Element) -> list[Element]:
    candidates = ([message_el] if message_el.matches(_CONTENT_SELECTOR) else []) + message_el.query_selector_all(
        _CONTENT_SELECTOR
    )
    return [
        candidate
        for candidate in candidates
        if not any(other is not candidate and other.contains(candidate) for other in candidates)
    ]
