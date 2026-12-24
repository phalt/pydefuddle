"""Port of upstream ``src/extractors/claude.ts``."""

from typing import Any

from pydefuddle._js import js_re, slice_utf16, trim
from pydefuddle.dom import Document
from pydefuddle.extractors._base import ExtractorOptions
from pydefuddle.extractors._conversation import ConversationExtractor, ConversationMessage, ConversationMetadata

_MESSAGE_SELECTOR = 'div[data-testid="user-message"], div[data-testid="assistant-message"], div.font-claude-response'
_TITLE_SUFFIX = js_re(r"/ - Claude$/")
_ZERO_WIDTH_SPACE = js_re(r"/\u200B/g")
_EMPTY_PARAGRAPH = js_re(r"/<p[^>]*>\s*<\/p>/g")


class ClaudeExtractor(ConversationExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        # Both the user and the assistant message blocks.
        self.articles = document.query_selector_all(_MESSAGE_SELECTOR)

    def can_extract(self) -> bool:
        return len(self.articles) > 0

    def extract_messages(self) -> list[ConversationMessage]:
        messages: list[ConversationMessage] = []
        for article in self.articles:
            if article.has_attribute("data-testid"):
                if article.get_attribute("data-testid") != "user-message":
                    continue
                role = "you"
                content = article.inner_html
            elif article.class_list.contains("font-claude-response"):
                body = article.query_selector(".standard-markdown") or article
                role = "assistant"
                content = body.inner_html
            else:
                continue

            if not content:
                continue
            # Normalized as the ChatGPT extractor does.
            content = _EMPTY_PARAGRAPH.replace(_ZERO_WIDTH_SPACE.replace(content, ""), "")
            messages.append(
                ConversationMessage(
                    author="You" if role == "you" else "Claude",
                    content=trim(content),
                    metadata={"role": role},
                )
            )
        return messages

    def get_metadata(self) -> ConversationMetadata:
        messages = self.extract_messages()
        return ConversationMetadata(
            title=self._title(),
            site="Claude",
            description=f"Claude conversation with {len(messages)} messages",
        )

    def _title(self) -> str:
        page_title = trim(self.document.title)
        if page_title and page_title != "Claude":
            return _TITLE_SUFFIX.replace(page_title, "")
        header_title = self.document.query_selector("header .font-tiempos")
        if header_title is not None and (text := trim(header_title.text_content)):
            return text
        # Fall back to the first user message.
        first = self.articles[0].query_selector('[data-testid="user-message"]') if self.articles else None
        if first is not None:
            return slice_utf16(first.text_content, 50, "...")
        return "Claude Conversation"
