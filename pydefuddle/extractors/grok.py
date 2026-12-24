"""Port of upstream ``src/extractors/grok.ts``."""

import logging
import re
from typing import Any

from pydefuddle._js import js_re, slice_utf16, trim
from pydefuddle._url import parse_url
from pydefuddle.dom import Document, Element
from pydefuddle.extractors._base import ExtractorOptions
from pydefuddle.extractors._conversation import (
    ConversationExtractor,
    ConversationMessage,
    ConversationMetadata,
    Footnote,
)
from pydefuddle.utils.dom import escape_html

logger = logging.getLogger("pydefuddle")

# These selectors lean on CSS utility classes, and break if Grok changes its interface.
_MESSAGE_CONTAINER = ".relative.group.flex.flex-col.justify-center.w-full"
_DEEP_SEARCH_ARTIFACT = ".relative.border.border-border-l1.bg-surface-base"

_LINK = js_re(r"""/<a\s+(?:[^>]*?\s+)?href="([^"]*)"[^>]*>(.*?)<\/a>/gi""")
_HTTP_URL = js_re(r"/^https?:\/\//i")
_TITLE_SUFFIX = js_re(r"/\s-\s*Grok$/")
_WWW_PREFIX = js_re(r"/^www\./")


class GrokExtractor(ConversationExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self.message_bubbles = document.query_selector_all(_MESSAGE_CONTAINER)
        self.footnotes: list[Footnote] = []

    def can_extract(self) -> bool:
        return len(self.message_bubbles) > 0

    def extract_messages(self) -> list[ConversationMessage]:
        messages: list[ConversationMessage] = []
        self.footnotes = []

        for container in self.message_bubbles:
            # The layout classes "items-end" and "items-start" tell the two apart.
            is_user = container.class_list.contains("items-end")
            is_grok = container.class_list.contains("items-start")
            if not is_user and not is_grok:
                continue

            bubble = container.query_selector(".message-bubble")
            if bubble is None:
                continue

            if is_user:
                # The text of a user bubble is the content, which is simpler and less brittle than
                # picking out its spans.
                content = bubble.text_content
                role = "user"
                author = "You"
            else:
                role = "assistant"
                author = "Grok"
                clone = bubble.clone_node(True)
                assert isinstance(clone, Element)
                artifact = clone.query_selector(_DEEP_SEARCH_ARTIFACT)
                if artifact is not None:
                    artifact.remove()
                content = self._process_footnotes(clone.inner_html)

            if trim(content):
                messages.append(ConversationMessage(author=author, content=trim(content), metadata={"role": role}))
        return messages

    def get_footnotes(self) -> list[Footnote]:
        return self.footnotes

    def get_metadata(self) -> ConversationMetadata:
        count = len(self.message_bubbles)
        return ConversationMetadata(
            title=self._title(), site="Grok", description=f"Grok conversation with {count} messages"
        )

    def _title(self) -> str:
        page_title = trim(self.document.title)
        if page_title and page_title != "Grok" and not page_title.startswith("Grok by "):
            return trim(_TITLE_SUFFIX.replace(page_title, ""))

        # Fall back to the first user message bubble.
        first_user = self.document.query_selector(f"{_MESSAGE_CONTAINER}.items-end")
        if first_user is not None:
            bubble = first_user.query_selector(".message-bubble")
            if bubble is not None:
                return slice_utf16(trim(bubble.text_content), 50, "...")
        return "Grok Conversation"

    def _process_footnotes(self, content: str) -> str:
        def reference(m: re.Match[str]) -> str:
            url, text = m[1], m[2]
            # Leave an internal anchor, an empty URL and any other protocol alone.
            if not url or url.startswith("#") or not _HTTP_URL.test(url):
                return m[0]

            number = next((i for i, note in enumerate(self.footnotes, 1) if note.url == url), None)
            if number is None:
                try:
                    domain = _WWW_PREFIX.replace(parse_url(url).hostname or "", "")
                except ValueError:
                    logger.warning("GrokExtractor: Could not parse URL for footnote: %s", url)
                    domain = url
                link = (
                    f'<a href="{escape_html(url)}" target="_blank" rel="noopener noreferrer">{escape_html(domain)}</a>'
                )
                self.footnotes.append(Footnote(url=url, text=link))
                number = len(self.footnotes)

            return (
                f'{text}<sup id="fnref:{number}" class="footnote-ref">'
                f'<a href="#fn:{number}" class="footnote-link">{number}</a></sup>'
            )

        return _LINK.replace(content, reference)
