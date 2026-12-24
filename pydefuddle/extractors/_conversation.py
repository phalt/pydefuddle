"""Port of upstream ``src/extractors/_conversation.ts``, the base for chat extractors."""

from dataclasses import dataclass, field

from pydefuddle._js import js_re, trim
from pydefuddle.dom import parse_document
from pydefuddle.extractors._base import BaseExtractor, ExtractorResult
from pydefuddle.utils.dom import escape_html, parse_html


@dataclass
class ConversationMessage:
    author: str
    # HTML
    content: str
    timestamp: str = ""
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass
class ConversationMetadata:
    title: str
    site: str
    description: str = ""


@dataclass
class Footnote:
    url: str
    # HTML
    text: str


_PARAGRAPH = js_re(r"/<p[^>]*>[\s\S]*?<\/p>/i")
_ATTRIBUTE_KEY = js_re(r"/^[a-z][a-z0-9-]*$/i")


class ConversationExtractor(BaseExtractor):
    def extract_messages(self) -> list[ConversationMessage]:
        raise NotImplementedError

    def get_metadata(self) -> ConversationMetadata:
        raise NotImplementedError

    def get_footnotes(self) -> list[Footnote]:
        return []

    def extract(self) -> ExtractorResult:
        from pydefuddle.defuddle import Defuddle
        from pydefuddle.types import DefuddleOptions

        messages = self.extract_messages()
        metadata = self.get_metadata()
        document = parse_document("<!DOCTYPE html><html><head><title></title></head><body></body></html>")
        article = document.create_element("article")
        article.append_child(parse_html(document, _content_html(messages, self.get_footnotes())))
        assert document.body is not None
        document.body.append_child(article)
        result = Defuddle(document, url="about:blank", options=DefuddleOptions(markdown=False)).parse()
        return ExtractorResult(
            content_html=result.content,
            variables={
                "title": metadata.title or "Conversation",
                "site": metadata.site,
                "description": metadata.description or f"{metadata.site} conversation with {len(messages)} messages",
                "wordCount": str(result.word_count),
            },
        )


def _footnote_links(n: int, note: Footnote) -> str:
    back = f'<a href="#fnref:{n}" class="footnote-backref">↩</a>'
    return f'<a href="{escape_html(note.url)}" target="_blank">{note.text}</a>&nbsp;{back}'


def _content_html(messages: list[ConversationMessage], footnotes: list[Footnote]) -> str:
    parts = []
    for i, message in enumerate(messages):
        timestamp = (
            f'<div class="message-timestamp">{escape_html(message.timestamp)}</div>' if message.timestamp else ""
        )
        content = message.content if _PARAGRAPH.test(message.content) else f"<p>{message.content}</p>"
        attributes = " ".join(
            f'data-{key}="{escape_html(value)}"' for key, value in message.metadata.items() if _ATTRIBUTE_KEY.test(key)
        )
        rule = "\n<hr>" if i < len(messages) - 1 else ""
        parts.append(f"""
			<div class="message message-{escape_html(message.author.lower())}" {attributes}>
				<div class="message-header">
					<p class="message-author"><strong>{escape_html(message.author)}</strong></p>
					{timestamp}
				</div>
				<div class="message-content">
					{content}
				</div>
			</div>{rule}""")
    footnotes_html = ""
    if footnotes:
        items = "".join(
            f"""
						<li class="footnote" id="fn:{n}">
							<p>
								{_footnote_links(n, note)}
							</p>
						</li>
					"""
            for n, note in enumerate(footnotes, 1)
        )
        footnotes_html = f"""
			<div id="footnotes">
				<ol>
					{items}
				</ol>
			</div>"""
    messages_html = trim("\n".join(parts))
    return trim(f"{messages_html}\n{footnotes_html}")
