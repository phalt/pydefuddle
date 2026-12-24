"""Port of upstream ``src/extractors/medium.ts``."""

from typing import Any

from pydefuddle._js import js_re, slice_utf16, trim
from pydefuddle.dom import Document, Element
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult

# UI text that stands alone in its own element.
_UI_TEXT = frozenset(
    [
        "Member-only story",
        "Listen",
        "Share",
        "Top highlight",
        "·",
        "Press enter or click to view image in full size",
    ]
)
_DATE = js_re(r"/^\w{3}\s+\d{1,2},\s+\d{4}/")
_RELATIVE_DATE = js_re(r"/^·\s*\d+\s*\w+\s*ago$/")
_READ_TIME = js_re(r"/^·?\s*\d+\s*min\s*read$/")
_PUNCTUATION_ONLY = js_re(r"/^[\d\W]+$/")
_SPACES = js_re(r"/\s+/g")


def _text(el: Element | None) -> str:
    return trim(el.text_content) if el is not None else ""


class MediumExtractor(BaseExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self.article = document.query_selector("article.meteredContent") or document.query_selector("article")

    def can_extract(self) -> bool:
        if self.article is None:
            return False
        if self.article.class_list.contains("meteredContent"):
            return True
        return self._meta("og:site_name") == "Medium" or self._meta("al:android:app_name") == "Medium"

    def extract(self) -> ExtractorResult:
        publication = self._publication()
        return ExtractorResult(
            # Run the standard pipeline on the article element.
            content_selector="article",
            variables={
                "title": self._title(),
                "author": _text(self.document.query_selector('[data-testid="authorName"]')),
                "site": publication or "Medium",
                "description": self._subtitle() or self._description(),
            },
        )

    def prepare_document(self, doc: Document) -> None:
        article = doc.query_selector("article.meteredContent") or doc.query_selector("article")
        if article is not None:
            _clean_article(article)

    def _meta(self, name: str) -> str:
        meta = self.document.query_selector(f'meta[property="{name}"]')
        return (meta.get_attribute("content") if meta is not None else None) or ""

    def _title(self) -> str:
        story_title = self.document.query_selector('[data-testid="storyTitle"]')
        if story_title is not None:
            return trim(story_title.text_content)
        return _text(self.article.query_selector("h1")) if self.article is not None else ""

    def _subtitle(self) -> str:
        return _text(self.document.query_selector(".pw-subtitle-paragraph"))

    def _publication(self) -> str:
        site_name = self._meta("og:site_name")
        if site_name and site_name != "Medium":
            return site_name
        schemas = self.schema_org_data if isinstance(self.schema_org_data, list) else [self.schema_org_data]
        for schema in schemas:
            if isinstance(schema, dict) and isinstance(schema.get("publisher"), dict):
                if name := schema["publisher"].get("name"):
                    return name
        return ""

    def _description(self) -> str:
        if self.article is None:
            return ""
        # Clean a copy so the description skips UI text without changing the page.
        article = self.article.clone_node(True)
        assert isinstance(article, Element)
        _clean_article(article)
        for paragraph in article.query_selector_all("p"):
            text = trim(paragraph.text_content)
            if len(text) < 3 or _PUNCTUATION_ONLY.test(text):
                continue
            return _SPACES.replace(slice_utf16(text, 140), " ")
        return ""


def _clean_article(article: Element) -> None:
    """Remove Medium UI elements before the standard pipeline reads the article."""
    # The pipeline removes [role="button"] elements, which would take these images with them.
    for button in article.query_selector_all('figure [role="button"]'):
        button.replace_with(*button.child_nodes)
    for el in article.query_selector_all('[role="tooltip"]'):
        el.remove_attribute("role")
    for link in article.query_selector_all('a[href*="medium.com/plans"]'):
        # Remove the closest block-level ancestor, which wraps only the subscription promo.
        wrapper = link.closest("div")
        if wrapper is not None and wrapper is not article:
            wrapper.remove()
        else:
            link.remove()
    for el in article.query_selector_all('[data-testid="post-preview"]'):
        el.remove()
    for el in article.query_selector_all(
        '[data-testid*="Clap"], [data-testid*="Bookmark"], [data-testid*="Share"], [data-testid*="Response"]'
    ):
        el.remove()
    for el in article.query_selector_all(
        '[data-testid="authorPhoto"], [data-testid="authorName"], [data-testid="storyReadTime"]'
    ):
        el.remove()
    for el in article.query_selector_all("p, span, div"):
        text = trim(el.text_content)
        if not text:
            continue
        if text in _UI_TEXT:
            el.remove()
        elif _DATE.test(text) and len(text) < 30:
            el.remove()
        elif _RELATIVE_DATE.test(text):
            el.remove()
        elif _READ_TIME.test(text):
            el.remove()
