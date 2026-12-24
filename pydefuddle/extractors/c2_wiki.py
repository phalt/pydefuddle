"""Port of upstream ``src/extractors/c2-wiki.ts``."""

from typing import Any

from pydefuddle._js import js_re, truthy
from pydefuddle._url import InvalidURL, parse_url
from pydefuddle.dom import Document
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.utils.dom import escape_html, is_dangerous_url

C2_API = "https://c2.com/wiki/remodel/pages/"
FETCH_TIMEOUT = 4.0

_PAGE_TITLE = js_re(r"/[?&]([A-Za-z]\w*)/")
_CAMEL_CASE = js_re(r"/([a-z])([A-Z])/g")
_LINE_CONTINUATION = js_re("/\\\\\n/g")
_LINE_END = js_re(r"/\r?\n/")
_BLANK = js_re(r"/^\s*$/")
_RULE = js_re(r"/^-----*/")
_DEFINITION = js_re(r"/^(\t+)(.+):\t/")
_TAB_BULLET = js_re(r"/^(\t+)\*/")
_STAR_BULLET = js_re(r"/^(\*+)/")
_NUMBER = js_re(r"/^(\t+)\d+\.?/")
_INDENTED = js_re(r"/^\s/")
_BOLD = js_re(r"/'''(.*?)'''/g")
_ITALIC = js_re(r"/''(.*?)''/g")
_BARE_URL = js_re(
    r"""/\b(https?|ftp|mailto|file|telnet|news):(?:(?!&(?:lt|gt|quot);)[^\s<>[\]"'()])*(?:(?!&(?:lt|gt|quot);)[^\s<>[\]"'(),.?])/g"""
)
_IMAGE_URL = js_re(r"/\.(gif|jpg|jpeg|png)$/i")


def _page_field(json: Any, name: str) -> Any:
    """``json?.name``, for the JSON the wiki answers with."""
    return json.get(name) if isinstance(json, dict) else None


def _escape_attr(text: str) -> str:
    return text.replace('"', "&quot;").replace("'", "&#39;")


class C2WikiExtractor(BaseExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self._page_title: str | None = ""
        self._has_page_title = False

    def can_extract(self) -> bool:
        return False

    def can_extract_async(self) -> bool:
        return self._get_page_title() is not None

    def prefers_async(self) -> bool:
        return True

    def extract(self) -> ExtractorResult:
        return ExtractorResult()

    async def extract_async(self) -> ExtractorResult:
        title = self._get_page_title()
        if not title:
            return ExtractorResult()

        response = await self.fetch(C2_API + title, timeout=FETCH_TIMEOUT)
        json = response.json()
        if not truthy(_page_field(json, "text")):
            return ExtractorResult()

        variables = {"title": _CAMEL_CASE.replace(title, "$1 $2"), "site": "C2 Wiki"}
        date = _page_field(json, "date")
        if truthy(date):
            variables["published"] = date
        return ExtractorResult(content_html=self._render_page(json), variables=variables)

    def _get_page_title(self) -> str | None:
        if self._has_page_title:
            return self._page_title
        self._has_page_title = True
        try:
            match = _PAGE_TITLE.match(parse_url(self.url).search)
            self._page_title = match[1] if match else "WelcomeVisitors"
        except InvalidURL:
            self._page_title = None
        return self._page_title

    def _render_page(self, json: Any) -> str:
        date = _page_field(json, "date")
        footer = f"<hr><p>Last edit {escape_html(date)}</p>" if truthy(date) else ""
        return self._markup(_page_field(json, "text")) + footer

    def _markup(self, text: str) -> str:
        parts: list[str] = []
        open_tags: list[str] = []
        for line in _LINE_END.split(_LINE_CONTINUATION.replace(text, " ")):
            # Escape the source before the generated wiki markup is added.
            parts.append(self._apply_inline(self._apply_bullets(escape_html(line), open_tags)))
        while open_tags:
            parts.append(f"</{open_tags.pop()}>")
        return "\n".join(parts)

    def _apply_bullets(self, text: str, open_tags: list[str]) -> str:
        """Open and close the list tags this line needs. Changes ``open_tags`` in place."""
        prefix = ""

        def close_to_depth(depth: int, tag: str = "") -> None:
            nonlocal prefix
            while len(open_tags) > depth:
                prefix += f"</{open_tags.pop()}>"
            if tag and len(open_tags) < depth:
                while len(open_tags) < depth:
                    prefix += f"<{tag}>"
                    open_tags.append(tag)
            elif tag and len(open_tags) == depth and open_tags[depth - 1] != tag:
                prefix += f"</{open_tags.pop()}><{tag}>"
                open_tags.append(tag)

        if _BLANK.test(text):
            if any(tag in ("ul", "ol", "dl") for tag in open_tags):
                return ""
            close_to_depth(0)
            return prefix + "<p></p>"

        if _RULE.test(text):
            close_to_depth(0)
            return prefix + "<hr>"

        definition = _DEFINITION.match(text)
        if definition:
            close_to_depth(len(definition[1]), "dl")
            return prefix + f"<dt>{definition[2]}<dd>" + text[len(definition[0]) :]

        for pattern, tag in ((_TAB_BULLET, "ul"), (_STAR_BULLET, "ul"), (_NUMBER, "ol")):
            match = pattern.match(text)
            if match:
                close_to_depth(len(match[1]), tag)
                return prefix + "<li>" + text[len(match[0]) :]

        if _INDENTED.test(text):
            close_to_depth(1, "pre")
            return prefix + text

        close_to_depth(0)
        return prefix + text

    def _apply_inline(self, text: str) -> str:
        text = _BOLD.replace(text, "<strong>$1</strong>")
        text = _ITALIC.replace(text, "<em>$1</em>")

        def link(match: Any) -> str:
            url = match[0]
            # The text is escaped before this runs, so do not escape & again.
            if is_dangerous_url(url):
                return url
            if _IMAGE_URL.test(url):
                return f'<img src="{_escape_attr(url)}">'
            return f'<a href="{_escape_attr(url)}" rel="nofollow" target="_blank">{url}</a>'

        return _BARE_URL.replace(text, link)
