"""Port of upstream ``src/extractors/linkedin.ts``."""

from typing import Any

from pydefuddle._js import js_re, slice_utf16, trim
from pydefuddle.dom import Document, Element
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.extractors._comments import CommentData, build_comment_tree, build_content_html, build_quoted_post
from pydefuddle.utils.dom import escape_html

_COMMENTARY = ".update-components-text.update-components-update-v2__commentary"
_ACTOR_BADGES = ".update-components-actor__supplementary-actor-info, .text-view-model__verified-icon"
_AUTHOR_BADGES = ".text-view-model__verified-icon, .update-components-actor__supplementary-actor-info"

_HTML_COMMENT = js_re(r"/<!--.*?-->/g")
_PARAGRAPH_BREAK = js_re(r"/(?:<br\s*\/?>\s*){2,}|\n{2,}/")
_LINE_BREAK = js_re(r"/<br\s*\/?>/g")
_SPACES = js_re(r"/\s+/g")
_RELATIVE_DATE = js_re(r"/^(\d+\w+)/")


def _text(el: Element | None) -> str:
    return trim(el.text_content) if el is not None else ""


class LinkedInExtractor(BaseExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self.post_article = document.query_selector('[role="article"].feed-shared-update-v2')

    def can_extract(self) -> bool:
        return self.post_article is not None

    def extract(self) -> ExtractorResult:
        comments = self._comments() if self.options.include_replies is not False else ""
        author = self._author_name()
        return ExtractorResult(
            content_html=build_content_html("linkedin", self._post_content(), comments),
            variables={
                "title": self.post_title(author, "LinkedIn"),
                "author": author,
                "site": "LinkedIn",
                "description": self._description(),
            },
        )

    def _post_content(self) -> str:
        if self.post_article is None:
            return ""

        # The main post text comes from the top-level commentary, not from a quoted post nested
        # inside it.
        quoted_wrapper = self.post_article.query_selector(".feed-shared-update-v2__update-content-wrapper")
        text_el = self.post_article.query_selector(_COMMENTARY)
        text = ""
        if text_el is not None and (quoted_wrapper is None or not quoted_wrapper.contains(text_el)):
            text = self._clean_text_content(text_el)

        html = text
        if images := self._images():
            html += f"\n{images}"
        if video := self._video():
            html += f"\n{video}"
        if quoted_post := self._quoted_post(quoted_wrapper):
            html += f"\n{quoted_post}"
        return html

    def _visible_text(self, el: Element, also_remove: str = "") -> str:
        """The visible text, without the screen-reader duplicates and any extra selectors."""
        clone = el.clone_node(True)
        assert isinstance(clone, Element)
        selector = f".visually-hidden, {also_remove}" if also_remove else ".visually-hidden"
        for hidden in clone.query_selector_all(selector):
            hidden.remove()
        return trim(clone.text_content)

    def _clean_text_content(self, el: Element) -> str:
        clone = el.clone_node(True)
        assert isinstance(clone, Element)
        for hidden in clone.query_selector_all(
            ".visually-hidden, .feed-shared-inline-show-more-text__see-more-less-toggle"
        ):
            hidden.remove()

        # Keep the href and the text of a link, and drop LinkedIn's own attributes.
        for link in clone.query_selector_all("a"):
            href = link.get_attribute("href") or ""
            text = trim(link.text_content)
            if href and text:
                clean_link = self.document.create_element("a")
                clean_link.set_attribute("href", href)
                clean_link.text_content = text
                link.replace_with(clean_link)
            else:
                link.replace_with(link.text_content or "")

        for wrapper in clone.query_selector_all("span, div"):
            wrapper.replace_with(*wrapper.child_nodes)

        html = _HTML_COMMENT.replace(trim(clone.inner_html), "")
        paragraphs = [
            cleaned
            for part in _PARAGRAPH_BREAK.split(html)
            if (cleaned := trim(_SPACES.replace(_LINE_BREAK.replace(part, " "), " ")))
        ]
        return "\n".join(f"<p>{paragraph}</p>" for paragraph in paragraphs)

    def _quoted_post(self, wrapper: Element | None) -> str:
        if wrapper is None:
            return ""

        actor_title = wrapper.query_selector(".update-components-actor__title")
        author = self._visible_text(actor_title, _ACTOR_BADGES) if actor_title is not None else ""

        # The sub-description holds a relative date, such as "1w • 🌐".
        date = ""
        sub_description = wrapper.query_selector(".update-components-actor__sub-description")
        if sub_description is not None:
            visible = sub_description.query_selector('[aria-hidden="true"]') or sub_description
            m = _RELATIVE_DATE.match(trim(visible.text_content))
            date = m[1] if m else ""

        text_el = wrapper.query_selector(_COMMENTARY)
        link_el = wrapper.query_selector("a.update-components-mini-update-v2__link-to-details-page")
        post_url = (link_el.get_attribute("href") or "") if link_el is not None else ""
        url = ""
        if post_url:
            absolute = post_url if post_url.startswith("http") else f"https://www.linkedin.com{post_url}"
            url = absolute.split("?")[0]

        return build_quoted_post(
            content=self._clean_text_content(text_el) if text_el is not None else "",
            author=author,
            date=date,
            url=url,
        )

    def _images(self) -> str:
        if self.post_article is None:
            return ""
        images = []
        for img in self.post_article.query_selector_all(".update-components-image img, .feed-shared-image img"):
            src = img.get_attribute("src") or ""
            alt = img.get_attribute("alt") or ""
            if src and "profile-displayphoto" not in src and "avm-avatar" not in src:
                images.append(f'<img src="{escape_html(src)}" alt="{escape_html(alt)}" />')
        return "\n".join(images)

    def _video(self) -> str:
        if self.post_article is None:
            return ""
        video = self.post_article.query_selector(".update-components-linkedin-video video[poster]")
        if video is None:
            return ""
        return f'<img src="{escape_html(video.get_attribute("poster") or "")}" alt="Video thumbnail" />'

    def _comments(self) -> str:
        if self.post_article is None:
            return ""
        comments: list[CommentData] = []
        for comment in self.post_article.query_selector_all(
            "article.comments-comment-entity:not(.comments-comment-entity--reply)"
        ):
            if (data := self._comment_data(comment, 0)) is not None:
                comments.append(data)
            for reply in comment.query_selector_all(".comments-replies-list article.comments-comment-entity--reply"):
                if (reply_data := self._comment_data(reply, 1)) is not None:
                    comments.append(reply_data)
        return build_comment_tree(comments) if comments else ""

    def _comment_data(self, comment: Element, depth: int) -> CommentData | None:
        author = _text(comment.query_selector(".comments-comment-meta__description-title"))
        if not author:
            return None

        text_el = comment.query_selector(".comments-comment-entity__content .update-components-text")
        profile_link = comment.query_selector("a.comments-comment-meta__description-container")
        profile_href = ((profile_link.get_attribute("href") or "") if profile_link is not None else "").split("?")[0]
        url = ""
        if profile_href:
            url = profile_href if profile_href.startswith("http") else f"https://www.linkedin.com{profile_href}"
        reactions = _text(
            comment.query_selector(".comments-comment-social-bar__reactions-count--cr span.v-align-middle")
        )
        return CommentData(
            author=author,
            date=_text(comment.query_selector("time.comments-comment-meta__data")),
            content=self._clean_text_content(text_el) if text_el is not None else "",
            depth=depth,
            score=f"{reactions} reactions" if reactions else "",
            url=url,
        )

    def _author_name(self) -> str:
        if self.post_article is None:
            return ""
        name_el = self.post_article.query_selector(".update-components-actor__title")
        if name_el is None:
            return ""
        return self._visible_text(name_el, _AUTHOR_BADGES)

    def _description(self) -> str:
        if self.post_article is None:
            return ""
        # Skip the text inside a quoted post, as _post_content does.
        quoted_wrapper = self.post_article.query_selector(".feed-shared-update-v2__update-content-wrapper")
        text_el = self.post_article.query_selector(_COMMENTARY)
        if text_el is None or (quoted_wrapper is not None and quoted_wrapper.contains(text_el)):
            return ""
        return _SPACES.replace(slice_utf16(self._visible_text(text_el), 140), " ")
