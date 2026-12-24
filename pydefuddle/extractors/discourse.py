"""Port of upstream ``src/extractors/discourse.ts``."""

from typing import Any

from pydefuddle._date import from_timestamp, parse_date, to_iso_string
from pydefuddle._js import js_re, parse_int, slice_utf16, trim
from pydefuddle._url import InvalidURL, parse_url
from pydefuddle.dom import Document, Element
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.extractors._comments import CommentData, build_comment_tree, build_content_html

_SPACES = js_re(r"/\s+/g")


class DiscourseExtractor(BaseExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        generator = self.document.query_selector('meta[name="generator"]')
        content = (generator and generator.get_attribute("content")) or ""
        self.is_discourse = content.startswith("Discourse")

    def can_extract(self) -> bool:
        return self.is_discourse and self.document.query_selector(".topic-post") is not None

    def extract(self) -> ExtractorResult:
        site_name = self.document.query_selector('meta[property="og:site_name"]')
        published = self._get_published_date()

        posts = self.document.query_selector_all(".topic-post")
        op = next((post for post in posts if post.class_list.contains("topic-owner")), None)

        post_content = self._extract_post_content(op) if op else ""
        op_author = self._get_author(op) if op else ""

        replies = [post for post in posts if post is not op]
        comments = self._extract_comments(replies) if self.options.include_replies is not False else ""

        variables = {
            "title": self._get_topic_title(),
            "author": op_author or self._get_author(posts[0]),
            "site": ((site_name and site_name.get_attribute("content")) or "") or "Discourse",
            "description": _SPACES.replace(slice_utf16(self._get_post_text(op), 140), " ") if op else "",
        }
        if published:
            variables["published"] = published
        return ExtractorResult(
            content_html=build_content_html("discourse", post_content, comments), variables=variables
        )

    def _get_topic_title(self) -> str:
        fancy = self.document.query_selector(".fancy-title")
        if fancy:
            return trim(fancy.text_content)

        heading = self.document.query_selector("h1[data-topic-id]")
        if heading:
            clone = heading.clone_node(True)
            for el in clone.query_selector_all("svg, .topic-statuses"):
                el.remove()
            return trim(clone.text_content)

        return ""

    def _get_published_date(self) -> str:
        meta = self.document.query_selector('meta[property="article:published_time"]')
        if meta:
            date = parse_date(meta.get_attribute("content") or "")
            if date:
                return to_iso_string(date).split("T")[0]
        return ""

    def _get_author(self, post: Element) -> str:
        link = post.query_selector(".names a[data-user-card]")
        if not link:
            return ""
        return link.get_attribute("data-user-card") or trim(link.text_content)

    def _get_post_date(self, post: Element) -> str:
        date_el = post.query_selector(".relative-date[data-time]")
        if not date_el:
            return ""
        time = parse_int(date_el.get_attribute("data-time") or "0")
        if not time:
            return ""
        try:
            return to_iso_string(from_timestamp(time / 1000)).split("T")[0]
        except (OverflowError, ValueError):
            return ""

    def _get_post_permalink(self, post: Element) -> str:
        link = post.query_selector("a.post-date[href]")
        if not link:
            return ""
        href = link.get_attribute("href") or ""
        if not href:
            return ""
        try:
            return f"{parse_url(self.url).origin}{href}"
        except InvalidURL:
            return href

    def _get_like_count(self, post: Element) -> str:
        button = post.query_selector("button.like-count")
        count = trim(button.text_content) if button else ""
        return f"{count} likes" if count else ""

    def _get_post_text(self, post: Element) -> str:
        cooked = post.query_selector(".cooked")
        return trim(cooked.text_content) if cooked else ""

    def _extract_post_content(self, post: Element) -> str:
        cooked = post.query_selector(".cooked")
        if not cooked:
            return ""

        clone = cooked.clone_node(True)
        # Selection barriers and heading anchors are visual noise.
        for el in clone.query_selector_all(".cooked-selection-barrier, a.anchor"):
            el.remove()
        return clone.inner_html

    def _extract_comments(self, replies: list[Element]) -> str:
        if not replies:
            return ""
        return build_comment_tree(
            [
                CommentData(
                    author=self._get_author(post),
                    date=self._get_post_date(post),
                    content=self._extract_post_content(post),
                    depth=0,
                    score=self._get_like_count(post),
                    url=self._get_post_permalink(post),
                )
                for post in replies
            ]
        )
