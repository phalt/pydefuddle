"""Port of upstream ``src/extractors/substack.ts``: posts and notes."""

import json
from typing import Any

from pydefuddle._js import js_re, parse_float, trim
from pydefuddle.dom import Document, Element
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.utils.dom import escape_html

_INJECTED_ATTRIBUTE = "data-defuddle-substack-post"
_JSON_PARSE = 'JSON.parse("'

_CASE_BOUNDARY = js_re(r"/([a-z])([A-Z])/g")
_ABBREVIATED_DATE = js_re(r"/\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{1,2}),?\s+(\d{4})\b/")
_HANDLE_SUFFIX = js_re(r"/\s*\(@[^)]+\)\s*$/")
_SRCSET_ENTRY = js_re(r"/(.+?)\s+(\d+(?:\.\d+)?)w/g")
_LEADING_COMMA = js_re(r"/^,\s*/")
_CDN_WIDTH = js_re(r"/,w_\d+/g")
_CDN_CROP = js_re(r"/,c_\w+/g")
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def _field(value: Any, *keys: str) -> Any:
    """``value?.a?.b``: ``None`` unless every step holds an object with that key."""
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


class SubstackExtractor(BaseExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self.note_text: Element | None = None
        self.note_image: Element | None = None
        self.post_data: Any = None
        self.post_content_selector: str = ""
        self.injected_html = ""

        # A rendered post body comes first: the browser has it after React hydrates.
        if document.query_selector("div.body.markup") is not None:
            self.post_data = self._preload_data()
            self.post_content_selector = "div.body.markup"
            return

        # Without it, window._preloads carries the body, as curl and the worker see the page.
        self.post_data = self._preload_data()
        if _field(self.post_data, "body_html"):
            self.injected_html = self.post_data["body_html"]
            self.post_content_selector = f"[{_INJECTED_ATTRIBUTE}]"
            return

        # Otherwise this is a note, in a ProseMirror editor div. On a permalink page the note is
        # inside a feedPermalinkUnit container, and the other ProseMirror elements on the page
        # belong to the feed recommendations.
        permalink_unit = document.query_selector('[class*="feedPermalinkUnit"]')
        self.note_text = (permalink_unit or document).query_selector("div.ProseMirror.FeedProseMirror")
        if self.note_text is not None:
            body = self.note_text.closest('[class*="feedCommentBody"]:not([class*="feedCommentBodyInner"])')
            if body is not None:
                # The image grid can be a sibling of the body or of its parent wrapper.
                parent = body.parent_element
                for el in (body.next_element_sibling, parent.next_element_sibling if parent is not None else None):
                    if el is not None and "imageGrid" in (el.get_attribute("class") or ""):
                        self.note_image = el
                        break

    def can_extract(self) -> bool:
        return bool(self.post_content_selector) or self.note_text is not None

    def prepare_document(self, doc: Document) -> None:
        self.append_wrapper(doc, _INJECTED_ATTRIBUTE, self.injected_html)

    def extract(self) -> ExtractorResult:
        return self._extract_post() if self.post_content_selector else self._extract_note()

    def _extract_post(self) -> ExtractorResult:
        byline = self.document.query_selector('a[href*="substack.com/@"]')
        bylines = _field(self.post_data, "publishedBylines")
        first_byline = bylines[0] if isinstance(bylines, list) and bylines else None
        return ExtractorResult(
            content_selector=self.post_content_selector,
            variables={
                "title": _field(self.post_data, "title") or self._meta("og:title"),
                "author": _field(first_byline, "name") or (trim(byline.text_content) if byline is not None else ""),
                "site": "Substack",
                "description": _field(self.post_data, "subtitle") or self._meta("og:description"),
                "published": _field(self.post_data, "post_date") or self._byline_date() or "",
            },
        )

    def _extract_note(self) -> ExtractorResult:
        assert self.note_text is not None
        image_html = self._image_html()
        content = f"{self.note_text.outer_html}\n{image_html}" if image_html else self.note_text.outer_html
        title = self._meta("og:title")
        return ExtractorResult(
            content_html=content,
            variables={
                "title": title,
                "author": trim(_HANDLE_SUFFIX.replace(title, "")),
                "site": "Substack",
                "description": self._meta("og:description"),
            },
        )

    def _meta(self, name: str) -> str:
        meta = self.document.query_selector(f'meta[property="{name}"]')
        return (meta.get_attribute("content") if meta is not None else None) or ""

    def _byline_date(self) -> str:
        byline = self.document.query_selector('[class*="byline-wrapper"]')
        if byline is None:
            return ""
        # text_content runs adjacent words together ("ZhutovFeb"), so split at the case boundary.
        text = _CASE_BOUNDARY.replace(trim(byline.text_content), "$1 $2")
        # Substack writes abbreviated month names in the UI, as in "Feb 24, 2026".
        m = _ABBREVIATED_DATE.match(text)
        if not m:
            return ""
        return f"{m[3]}-{_MONTHS.index(m[1]) + 1:02d}-{m[2].zfill(2)}T00:00:00+00:00"

    def _preload_data(self) -> Any:
        script = self.document.query_selector("script#preloads-json")
        if script is not None and script.text_content:
            try:
                data = json.loads(script.text_content)
            except ValueError:
                data = None
            post = _field(data, "post")
            if post is None:
                post = _field(data, "feedData", "initialPost", "post")
            if _field(post, "body_html"):
                return post

        for script in self.document.query_selector_all("script"):
            text = script.text_content
            if "window._preloads" not in text or "body_html" not in text:
                continue
            start = text.find(_JSON_PARSE)
            if start == -1:
                continue
            start += len(_JSON_PARSE)
            i = start
            while i < len(text):
                if text[i] == "\\":
                    i += 2
                elif text[i] == '"':
                    break
                else:
                    i += 1
            try:
                post = _field(json.loads(json.loads(f'"{text[start:i]}"')), "feedData", "initialPost", "post")
            except ValueError:
                continue
            if _field(post, "body_html"):
                return post
        return None

    def _image_html(self) -> str:
        if self.note_image is None:
            return ""
        if og_image := self._meta("og:image"):
            return f'<img src="{escape_html(og_image)}" alt="" />'
        img = self.note_image.query_selector("img")
        if img is None:
            return ""
        src = _largest_src(img)
        return f'<img src="{escape_html(src)}" alt="" />' if src else ""


def _largest_src(img: Element) -> str:
    srcset = img.get_attribute("srcset") or ""
    if srcset:
        best_url = ""
        best_width = 0.0
        for index, m in enumerate(_SRCSET_ENTRY.finditer(srcset)):
            url = trim(m[1])
            if index > 0:
                url = _LEADING_COMMA.replace(url, "")
            width = parse_float(m[2]) or 0.0
            if url and width > best_width:
                best_width = width
                best_url = url
        if best_url:
            return _CDN_CROP.replace(_CDN_WIDTH.replace(best_url, ""), "")
    return img.get_attribute("src") or ""
