"""Port of upstream ``src/extractors/nytimes.ts``."""

import json
from typing import Any

from pydefuddle._js import js_re
from pydefuddle.dom import Document
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.utils.dom import escape_html as escape_attribute

_INJECTED_ATTRIBUTE = "data-defuddle-nyt"

_PRELOADED_DATA = js_re(r"/window\.__preloadedData\s*=\s*({[\s\S]+})\s*;?\s*$/")
_UNDEFINED_VALUE = js_re(r"/(?<=:)undefined(?=[,}\]])/g")
_HEADINGS = {"Heading2Block": "h2", "Heading3Block": "h3", "Heading4Block": "h4"}
# The widest crop first.
_RENDITIONS = ["superJumbo", "jumbo", "articleLarge"]


def _escape_text(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _field(value: Any, *keys: str) -> Any:
    """``value?.a?.b``: ``None`` unless every step holds an object with that key."""
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _blocks(value: Any) -> list[Any]:
    content = _field(value, "content")
    return content if isinstance(content, list) else []


class NytimesExtractor(BaseExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self.preloaded_data = self._preload_data()
        self.content_selector = ""
        self.rendered_html = ""

        if self.preloaded_data is not None:
            body = _field(self.preloaded_data, "sprinkledBody") or _field(self.preloaded_data, "body")
            if blocks := _blocks(body):
                self.rendered_html = _render_blocks(blocks)
                self.content_selector = f"[{_INJECTED_ATTRIBUTE}]"

    def can_extract(self) -> bool:
        return bool(self.content_selector)

    def prepare_document(self, doc: Document) -> None:
        self.append_wrapper(doc, _INJECTED_ATTRIBUTE, self.rendered_html)

    def extract(self) -> ExtractorResult:
        article = self.preloaded_data
        bylines = _field(article, "bylines")
        creators = _field(bylines[0], "creators") if isinstance(bylines, list) and bylines else None
        authors = [c["displayName"] for c in creators or [] if _field(c, "displayName")]
        return ExtractorResult(
            content_selector=self.content_selector,
            variables={
                "title": _field(article, "headline", "default") or "",
                "author": ", ".join(authors),
                "published": _field(article, "firstPublished") or "",
                "description": _field(article, "summary") or "",
            },
        )

    def _preload_data(self) -> Any:
        for script in self.document.query_selector_all("script:not([src])"):
            text = script.text_content
            if "window.__preloadedData" not in text:
                continue
            m = _PRELOADED_DATA.match(text)
            if not m:
                continue
            try:
                # The JSON carries JavaScript `undefined` values.
                data = json.loads(_UNDEFINED_VALUE.replace(m[1], "null"))
            except ValueError:
                return None
            return _field(data, "initialData", "data", "article")
        return None


def _render_blocks(blocks: list[Any]) -> str:
    parts = []
    for block in blocks:
        name = _field(block, "__typename")
        if name == "ParagraphBlock":
            parts.append(f"<p>{_render_inlines(_field(block, 'content'))}</p>")
        elif name in _HEADINGS:
            tag = _HEADINGS[name]
            parts.append(f"<{tag}>{_render_inlines(_field(block, 'content'))}</{tag}>")
        elif name == "ImageBlock":
            if image := _render_image(_field(block, "media")):
                parts.append(image)
        elif name in ("HeaderBasicBlock", "Dropzone"):
            # Structural blocks carry no content.
            continue
        elif _blocks(block):
            parts.append(f"<p>{_render_inlines(_field(block, 'content'))}</p>")
    return "\n".join(parts)


def _render_image(media: Any) -> str:
    if media is None:
        return ""
    src = _best_image_url(media)
    if not src:
        return ""
    caption = _field(media, "caption", "text") or ""
    alt = escape_attribute(_field(media, "altText") or caption or "")
    parts = [part for part in (caption, _field(media, "credit") or "") if part]
    image = f'<img src="{escape_attribute(src)}" alt="{alt}">'
    if not parts:
        return image
    return f"<figure>{image}<figcaption>{_escape_text(' '.join(parts))}</figcaption></figure>"


def _render_inlines(inlines: Any) -> str:
    if not isinstance(inlines, list):
        return ""
    parts = []
    for inline in inlines:
        text = _escape_text(_field(inline, "text") or "")
        formats = _field(inline, "formats")
        for fmt in formats if isinstance(formats, list) and formats else []:
            name = _field(fmt, "__typename")
            if name == "BoldFormat":
                text = f"<strong>{text}</strong>"
            elif name == "ItalicFormat":
                text = f"<em>{text}</em>"
            elif name == "LinkFormat" and _field(fmt, "url"):
                text = f'<a href="{escape_attribute(fmt["url"])}">{text}</a>'
        parts.append(text)
    return "".join(parts)


def _best_image_url(media: Any) -> str:
    crops = _field(media, "crops")
    if not isinstance(crops, list) or not crops:
        return ""
    for name in _RENDITIONS:
        for crop in crops:
            renditions = _field(crop, "renditions")
            if not isinstance(renditions, list):
                continue
            rendition = next((r for r in renditions if _field(r, "name") == name), None)
            if _field(rendition, "url"):
                return rendition["url"]
    for crop in crops:
        renditions = _field(crop, "renditions")
        if isinstance(renditions, list) and renditions and _field(renditions[0], "url"):
            return renditions[0]["url"]
    return ""
