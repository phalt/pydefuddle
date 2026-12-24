"""Port of upstream ``src/extractors/hackernews.ts``."""

import math
from dataclasses import dataclass
from typing import Any

from pydefuddle._js import js_re, parse_int, slice_utf16, trim, utf16
from pydefuddle.dom import Document, Element
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.extractors._comments import CommentData, build_comment, build_comment_tree, build_content_html
from pydefuddle.utils.dom import escape_html

_SITE_SUFFIX = js_re(r"/\s*\|\s*Hacker News$/")
_COMMENT_COUNT = js_re(r"/\d+\s*comment/")
_NBSP = js_re(r"/\u00a0/g")


@dataclass
class _Story:
    id: str
    title: str
    url: str
    site: str
    score: str
    author: str
    date: str
    comments: str
    comments_url: str


def _attr(el: Element | None, name: str) -> str:
    return (el.get_attribute(name) or "") if el is not None else ""


def _text(el: Element | None) -> str:
    return trim(el.text_content) if el is not None else ""


class HackerNewsExtractor(BaseExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self.main_post = document.query_selector(".fatitem")
        self.is_listing_page = self.main_post is None and len(document.query_selector_all("tr.athing")) > 1
        # A comment page carries an "on: <story title>" link but no story title row.
        self.is_comment_page = (
            self.main_post is not None
            and self.main_post.query_selector(".onstory") is not None
            and self.main_post.query_selector(".titleline") is None
        )
        # The tr.athing row holds both the metadata in .comhead and the text in .commtext. The
        # .comment div alone has neither the author nor the timestamp.
        self.main_comment = self.main_post.query_selector("tr.athing") if self.is_comment_page else None

    def can_extract(self) -> bool:
        return self.main_post is not None or self.is_listing_page

    def extract(self) -> ExtractorResult:
        if self.is_listing_page:
            return self._extract_listing()

        comments = self._extract_comments() if self.options.include_replies is not False else ""
        author = self._post_author()
        return ExtractorResult(
            content_html=build_content_html("hackernews", self._post_content(), comments),
            variables={
                "title": self._post_title(),
                "author": author,
                "site": "Hacker News",
                "description": (
                    f"Comment by {author} on Hacker News"
                    if self.is_comment_page
                    else f"{self._post_title()} - by {author} on Hacker News"
                ),
                "published": self._post_date(),
            },
        )

    def _extract_listing(self) -> ExtractorResult:
        more_link = self.document.query_selector(".morelink")
        title = trim(_SITE_SUFFIX.replace(self.document.title, "")) or "Hacker News"
        return ExtractorResult(
            content_html=_listing_html(self._stories(), more_link),
            variables={"title": title, "site": "Hacker News"},
        )

    def _stories(self) -> list[_Story]:
        stories = []
        for row in self.document.query_selector_all("tr.athing"):
            title_el = row.query_selector(".titleline a")
            if title_el is None:
                continue
            # The subtext row is the next sibling tr.
            sub_row = row.next_element_sibling
            sub_links = sub_row.query_selector_all("td.subtext a") if sub_row is not None else []
            last_link = sub_links[-1] if sub_links else None
            comments_text = trim(_NBSP.replace(last_link.text_content, " ")) if last_link is not None else ""
            row_id = _attr(row, "id")
            stories.append(
                _Story(
                    id=row_id,
                    title=_text(title_el),
                    url=_attr(title_el, "href"),
                    site=_text(row.query_selector(".sitestr")),
                    score=_text(sub_row.query_selector(".score")) if sub_row is not None else "",
                    author=_text(sub_row.query_selector('a[href^="user?id"]')) if sub_row is not None else "",
                    date=_attr(sub_row.query_selector(".age") if sub_row is not None else None, "title").split("T")[0],
                    comments=comments_text if _COMMENT_COUNT.test(comments_text) else "",
                    comments_url=f"https://news.ycombinator.com/item?id={row_id}" if row_id else "",
                )
            )
        return stories

    def _post_content(self) -> str:
        if self.main_post is None:
            return ""

        if self.is_comment_page and self.main_comment is not None:
            commtext = self.main_comment.query_selector(".commtext")
            timestamp = _attr(self.main_comment.query_selector(".age"), "title")
            return build_comment(
                CommentData(
                    author=_author(self.main_comment),
                    date=timestamp.split("T")[0],
                    content=commtext.inner_html if commtext is not None else "",
                    score=_text(self.main_comment.query_selector(".score")),
                )
            )

        title_row = self.main_post.query_selector("tr.athing")
        url = _attr(title_row.query_selector(".titleline a") if title_row is not None else None, "href")
        content = f'<p><a href="{url}" target="_blank">{url}</a></p>' if url else ""
        text = self.main_post.query_selector(".toptext")
        if text is not None:
            content += f'<div class="post-text">{text.inner_html}</div>'
        return content

    def _extract_comments(self) -> str:
        comments: list[CommentData] = []
        seen: set[str] = set()
        for comment in self.document.query_selector_all("tr.comtr"):
            comment_id = comment.get_attribute("id")
            if not comment_id or comment_id in seen:
                continue
            seen.add(comment_id)

            indent = parse_int(_attr(comment.query_selector(".ind img"), "width") or "0")
            comment_text = comment.query_selector(".commtext")
            if comment_text is None:
                continue
            comments.append(
                CommentData(
                    author=_author(comment),
                    date=_attr(comment.query_selector(".age"), "title").split("T")[0],
                    content=comment_text.inner_html,
                    depth=indent / 40 if indent is not None else math.nan,
                    score=_text(comment.query_selector(".score")),
                    url=f"https://news.ycombinator.com/item?id={comment_id}",
                )
            )
        return build_comment_tree(comments)

    def _post_title(self) -> str:
        if self.is_comment_page and self.main_comment is not None:
            comment_text = self.main_comment.query_selector(".commtext")
            text = comment_text.text_content if comment_text is not None else ""
            preview = slice_utf16(trim(text), 50) + ("..." if len(utf16(text)) > 50 else "")
            return f"Comment by {_author(self.main_comment)}: {preview}"
        return _text(self.main_post.query_selector(".titleline")) if self.main_post is not None else ""

    def _post_author(self) -> str:
        return _text(self.main_post.query_selector('a[href^="user?id"]')) if self.main_post is not None else ""

    def _post_date(self) -> str:
        if self.main_post is None:
            return ""
        return _attr(self.main_post.query_selector(".age"), "title").split("T")[0]


def _author(container: Element) -> str:
    link = container.query_selector('a[href^="user?id"]')
    return (link.text_content if link is not None else "") or "[deleted]"


def _listing_html(stories: list[_Story], more_link: Element | None) -> str:
    if not stories:
        return ""
    items = []
    for story in stories:
        html = f'<li><a href="{escape_html(story.url)}">{escape_html(story.title)}</a>'
        if story.site:
            html += f" <small>({escape_html(story.site)})</small>"
        meta = []
        if story.score:
            meta.append(escape_html(story.score))
        if story.author:
            meta.append(f"by {escape_html(story.author)}")
        if story.comments:
            meta.append(f'<a href="{escape_html(story.comments_url)}">{escape_html(story.comments)}</a>')
        if meta:
            html += f"<br><small>{' · '.join(meta)}</small>"
        items.append(html + "</li>")
    html = f"<ol>{''.join(items)}</ol>"
    if more_link is not None:
        text = _text(more_link) or "More"
        html += f'<p><a href="{escape_html(_attr(more_link, "href"))}">{escape_html(text)}</a></p>'
    return html
