"""Port of upstream ``src/extractors/lwn.ts``."""

from pydefuddle._date import parse_date, to_iso_string
from pydefuddle._js import js_re, trim
from pydefuddle.dom import Element
from pydefuddle.extractors._base import BaseExtractor, ExtractorResult
from pydefuddle.extractors._comments import CommentData, build_comment_tree, build_content_html
from pydefuddle.utils.dom import escape_html

_BYLINE_AUTHOR = js_re(r"/by\s+(\w+)/i")
_POSTED_DATE = js_re(r"/Posted\s+(\w+\s+\d+,\s+\d{4})/")


class LwnExtractor(BaseExtractor):
    def can_extract(self) -> bool:
        return (
            self.document.query_selector(".PageHeadline") is not None
            and self.document.query_selector(".ArticleText") is not None
        )

    def extract(self) -> ExtractorResult:
        main = self.document.query_selector(".ArticleText main")
        article = self._get_article_content(main) if main else ""
        comments = self._extract_comments(main) if self.options.include_replies is not False and main else ""

        byline_el = self.document.query_selector(".Byline")
        byline = trim(byline_el.text_content) if byline_el else ""
        title = self.document.query_selector(".PageHeadline h1")
        description = self.document.query_selector('meta[property="og:description"]')
        author = _BYLINE_AUTHOR.match(byline)

        return ExtractorResult(
            content_html=build_content_html("lwn", article, comments),
            variables={
                "title": trim(title.text_content) if title else "",
                "author": author[1] if author else "",
                "site": "LWN.net",
                "published": self._parse_date(byline),
                "description": (description and description.get_attribute("content")) or "",
            },
        )

    def _parse_date(self, text: str) -> str:
        match = _POSTED_DATE.match(text)
        if not match:
            return ""
        date = parse_date(match[1])
        return to_iso_string(date).split("T")[0] if date else ""

    def _get_article_content(self, main: Element) -> str:
        clone = main.clone_node(True)
        for el in clone.query_selector_all('details.CommentBox, form, a[name^="Comm"]'):
            el.remove()

        # Drop the <hr> and <br clear="all"> that separate the article from the comments.
        last = clone.last_element_child
        while last and (last.tag_name == "HR" or (last.tag_name == "BR" and last.get_attribute("clear"))):
            previous = last.previous_element_sibling
            last.remove()
            last = previous

        return clone.inner_html

    def _extract_comments(self, main: Element) -> str:
        comments = [
            data
            for box in main.query_selector_all("details.CommentBox")
            if (data := self._extract_comment_data(box, self._get_comment_depth(box, main)))
        ]
        return build_comment_tree(comments) if comments else ""

    def _get_comment_depth(self, el: Element, root: Element) -> int:
        depth = 0
        parent = el.parent_element
        while parent and parent is not root:
            if parent.tag_name == "DETAILS" and parent.class_list.contains("CommentBox"):
                depth += 1
            parent = parent.parent_element
        return depth

    def _extract_comment_data(self, box: Element, depth: int) -> CommentData | None:
        poster = box.query_selector(":scope > summary .CommentPoster")
        if not poster:
            return None

        name = poster.query_selector("b")
        link = poster.query_selector('a[href^="/Articles/"]')
        path = (link and link.get_attribute("href")) or ""
        title = box.query_selector(":scope > summary h3.CommentTitle")
        text = trim(title.text_content) if title else ""

        # The title only helps when it differs from the one the parent comment carries.
        parent_box = box.parent_element and box.parent_element.closest("details.CommentBox")
        parent_title = parent_box and parent_box.query_selector(":scope > summary h3.CommentTitle")
        unique = text if text and text != (trim(parent_title.text_content) if parent_title else "") else ""

        return CommentData(
            author=trim(name.text_content) if name else "",
            date=self._parse_date(poster.text_content),
            content=self._get_comment_content(box, unique),
            depth=depth,
            url=f"https://lwn.net{path}" if path else "",
        )

    def _get_comment_content(self, box: Element, title: str) -> str:
        content = f"<p><strong>{escape_html(title)}</strong></p>" if title else ""

        formatted = box.query_selector(":scope > .FormattedComment")
        if formatted:
            return content + formatted.inner_html

        # No comment body of its own, so keep the direct children that are not structure.
        container = self.document.create_element("div")
        for child in box.child_nodes:
            if isinstance(child, Element):
                tag = child.tag_name
                if tag in ("SUMMARY", "DETAILS", "FORM") or child.class_list.contains("CommentReplyButton"):
                    continue
                if tag == "A" and (child.get_attribute("name") or "").startswith("CommAnchor"):
                    continue
                if tag == "P" and not trim(child.text_content):
                    continue
            container.append_child(child.clone_node(True))
        return content + trim(container.inner_html)
