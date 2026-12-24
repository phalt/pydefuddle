"""Port of upstream ``src/extractors/gemini.ts``."""

from typing import Any

from pydefuddle._js import slice_utf16, trim
from pydefuddle._url import InvalidURL, parse_url
from pydefuddle.dom import Document
from pydefuddle.extractors._base import ExtractorOptions
from pydefuddle.extractors._conversation import (
    ConversationExtractor,
    ConversationMessage,
    ConversationMetadata,
    Footnote,
)
from pydefuddle.utils.dom import escape_html, parse_html


class GeminiExtractor(ConversationExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self.conversation_containers = document.query_selector_all("div.conversation-container")
        self.message_count: int | None = None

    def can_extract(self) -> bool:
        return len(self.conversation_containers) > 0

    def extract_messages(self) -> list[ConversationMessage]:
        self.message_count = 0
        messages: list[ConversationMessage] = []

        for container in self.conversation_containers:
            user_query = container.query_selector("user-query")
            if user_query is not None:
                query_text = user_query.query_selector(".query-text")
                if query_text is not None:
                    messages.append(
                        ConversationMessage(
                            author="You", content=trim(query_text.inner_html), metadata={"role": "user"}
                        )
                    )

            model_response = container.query_selector("model-response")
            if model_response is not None:
                content_element = model_response.query_selector(
                    "#extended-response-markdown-content"
                ) or model_response.query_selector(".model-response-text .markdown")
                if content_element is not None:
                    container_div = self.document.create_element("div")
                    container_div.append_child(parse_html(self.document, content_element.inner_html))
                    for el in container_div.query_selector_all(".table-content"):
                        # "table-content" is a partial selector in defuddle, which removes a table
                        # of contents, but in Gemini it is a real table and has to stay.
                        el.class_list.remove("table-content")
                    messages.append(
                        ConversationMessage(
                            author="Gemini",
                            content=trim(container_div.inner_html),
                            metadata={"role": "assistant"},
                        )
                    )

        self.message_count = len(messages)
        return messages

    def get_footnotes(self) -> list[Footnote]:
        """The sources of the answer.

        Upstream reads them only in a browser. Under Node it throws, because it tests for ``HTMLAnchorElement``.
        """
        footnotes = []
        for item in self.document.query_selector_all("browse-item"):
            link = item.query_selector("a")
            href = link.get_attribute("href") if link is not None else None
            if link is None or href is None:
                continue
            try:
                url = parse_url(href, self.document.url or "about:blank").href
            except InvalidURL:
                url = href
            domain, title = (
                trim(el.text_content) if (el := link.query_selector(selector)) else ""
                for selector in (".domain", ".title")
            )
            if url and (domain or title):
                footnotes.append(Footnote(url, escape_html(f"{domain}: {title}" if title else domain)))
        return footnotes

    def get_metadata(self) -> ConversationMetadata:
        count = self.message_count if self.message_count is not None else len(self.extract_messages())
        return ConversationMetadata(
            title=self._title(), site="Gemini", description=f"Gemini conversation with {count} messages"
        )

    def _title(self) -> str:
        page_title = trim(self.document.title)
        if page_title and page_title != "Gemini" and "Gemini" not in page_title:
            return page_title
        research_title = self.document.query_selector(".title-text")
        if research_title is not None and (text := trim(research_title.text_content)):
            return text
        first_query = (
            self.conversation_containers[0].query_selector(".query-text") if (self.conversation_containers) else None
        )
        if first_query is not None:
            return slice_utf16(first_query.text_content, 50, "...")
        return "Gemini Conversation"
