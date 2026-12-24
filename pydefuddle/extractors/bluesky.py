"""Port of upstream ``src/extractors/bluesky.ts``."""

from typing import Any

from pydefuddle._date import iso_day
from pydefuddle._js import js_re, slice_utf16, trim
from pydefuddle.dom import Document, Element
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.extractors._comments import CommentData, build_comment_tree, build_content_html, build_quoted_post
from pydefuddle.utils.dom import escape_html

_POST_ITEM = '[data-testid^="postThreadItem-by-"]'
_HANDLE = js_re(r"/^postThreadItem-by-(.+)$/")
_AVATAR_LABEL = js_re(r"/^(.+)'s avatar$/")
_BIDI_MARKS = js_re(r"/[\u200E\u200F\u200B]/g")
_SPACES = js_re(r"/\s+/g")
_SPACES_IN_LINE = js_re(r"/[^\S\n]+/g")
_LINES = js_re(r"/\n+/")


class BlueskyExtractor(BaseExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self.thread_screen = document.query_selector('[data-testid="postThreadScreen"]')
        self.post_items = self.thread_screen.query_selector_all(_POST_ITEM) if self.thread_screen else []

    def can_extract(self) -> bool:
        return len(self.post_items) > 0

    def extract(self) -> ExtractorResult:
        main_handle = self._handle(self.post_items[0])

        # Consecutive posts by the main author form the thread, the rest are replies.
        thread_items: list[Element] = []
        reply_items: list[Element] = []
        thread_ended = False
        for item in self.post_items:
            if not thread_ended and self._handle(item) == main_handle:
                thread_items.append(item)
            else:
                thread_ended = True
                reply_items.append(item)

        post_content = "\n<hr>\n".join(self._post_content(item) for item in thread_items)
        comments = self._extract_comments(reply_items) if self.options.include_replies is not False else ""

        author = self._display_name(self.post_items[0]) or f"@{main_handle}"
        published = self._published_date()
        variables = {
            "title": self.post_title(author, "Bluesky"),
            "author": author,
            "site": "Bluesky",
            "description": self._description(self.post_items[0]),
        }
        if published:
            variables["published"] = published
        return ExtractorResult(content_html=build_content_html("bluesky", post_content, comments), variables=variables)

    def _extract_comments(self, reply_items: list[Element]) -> str:
        if not reply_items:
            return ""
        comments = []
        depth = 0
        for item in reply_items:
            handle = self._handle(item)
            display_name = self._display_name(item)
            content = self._post_content(item)
            date = self._reply_date(item)
            permalink = self._permalink(item)
            # A thread line in the top spacer connects this post to the one above it.
            depth = depth + 1 if self._has_top_connector(item) else 0
            comments.append(
                CommentData(
                    author=f"{display_name} @{handle}" if display_name else f"@{handle}",
                    date=date,
                    content=content,
                    depth=depth,
                    url=permalink,
                )
            )
        return build_comment_tree(comments)

    def _has_top_connector(self, item: Element) -> bool:
        """True if the 12px spacer above the post holds a 2px thread line."""
        children = item.children
        if not children:
            return False
        for div in children[0].query_selector_all("div"):
            style = div.get_attribute("style") or ""
            if "width: 2px" in style and "background-color" in style:
                return True
        return False

    def _handle(self, item: Element) -> str:
        match = _HANDLE.match(item.get_attribute("data-testid") or "")
        return match[1] if match else ""

    def _display_name(self, item: Element) -> str:
        avatar_link = item.query_selector('a[aria-label*="avatar"]')
        if avatar_link is not None:
            match = _AVATAR_LABEL.match(avatar_link.get_attribute("aria-label") or "")
            if match:
                return match[1]

        for link in item.query_selector_all('a[href^="/profile/"]'):
            text = trim(link.text_content)
            if text and not text.startswith("@") and "avatar" not in text and "·" not in text:
                return text
        return ""

    def _published_date(self) -> str:
        meta = self.document.query_selector('meta[name="twitter:value1"]')
        return iso_day(meta.get_attribute("content") or "") if meta is not None else ""

    def _reply_date(self, item: Element) -> str:
        time_link = item.query_selector('a[href*="/post/"]')
        if time_link is None:
            return ""
        # The label reads "March 27, 2026 at 8:35 AM"; without " at " the date parses.
        label = time_link.get_attribute("aria-label") or ""
        return iso_day(label.replace(" at ", " ", 1)) if label else ""

    def _permalink(self, item: Element) -> str:
        link = item.query_selector('a[href*="/post/"]')
        if link is None:
            return ""
        href = link.get_attribute("href") or ""
        return href if href.startswith("http") else f"https://bsky.app{href}"

    def _post_content(self, item: Element) -> str:
        text_div = item.query_selector('div[data-word-wrap="1"]')
        parts = [
            self._clean_text(text_div) if text_div is not None else "",
            self._extract_images(item),
            self._extract_link_card(item),
            self._extract_quoted_post(item),
        ]
        return "\n".join(part for part in parts if part)

    def _clean_text(self, text_div: Element) -> str:
        clone = text_div.clone_node(True)
        assert isinstance(clone, Element)
        document = clone.owner_document
        assert document is not None

        # Mentions link to a DID, so rewrite them to the readable profile URL.
        for link in clone.query_selector_all('a[href*="/profile/"]'):
            text = trim(link.text_content)
            href = link.get_attribute("href") or ""
            if text.startswith("@"):
                clean_link = document.create_element("a")
                clean_link.set_attribute("href", f"https://bsky.app/profile/{text[1:]}")
                clean_link.text_content = text
                link.replace_with(clean_link)
            elif href.startswith("/profile/"):
                link.set_attribute("href", f"https://bsky.app{href}")

        # Keep the href and the text of an external link, drop its obfuscated classes.
        for link in clone.query_selector_all('a[href^="http"]'):
            clean_link = document.create_element("a")
            clean_link.set_attribute("href", link.get_attribute("href") or "")
            clean_link.text_content = trim(link.text_content)
            link.replace_with(clean_link)

        for el in clone.query_selector_all("span, div"):
            el.replace_with(*el.child_nodes)

        html = trim(clone.inner_html or clone.text_content)
        html = _BIDI_MARKS.replace(html, "")
        # Collapse spaces but keep the newlines that separate paragraphs.
        html = trim(_SPACES_IN_LINE.replace(html, " "))
        if not html:
            return ""
        return "\n".join(f"<p>{p}</p>" for p in (trim(p) for p in _LINES.split(html)) if p)

    def _extract_images(self, item: Element) -> str:
        images = []
        # Content images come from the feed CDN paths, avatars from another one.
        for img in item.query_selector_all('img[src*="/feed_thumbnail/"], img[src*="/feed_fullsize/"]'):
            src = img.get_attribute("src") or ""
            if not src:
                continue
            images.append(f'<img src="{escape_html(src.replace("/feed_thumbnail/", "/feed_fullsize/", 1))}" alt="" />')
        return "\n".join(images)

    def _extract_link_card(self, item: Element) -> str:
        """A link card is an ``<a>`` with the title in its label and a bordered container inside."""
        for link in item.query_selector_all('a[aria-label][href^="http"]'):
            if link.query_selector('div[style*="border"]') is None:
                continue
            href = link.get_attribute("href") or ""
            title = link.get_attribute("aria-label") or ""
            img = link.query_selector("img")
            if title:
                html = ""
                if img is not None:
                    src = img.get_attribute("src") or ""
                    html += (
                        f'<a href="{escape_html(href)}">'
                        f'<img src="{escape_html(src)}" alt="{escape_html(title)}" /></a>\n'
                    )
                return html + f'<p><a href="{escape_html(href)}">{escape_html(title)}</a></p>'
        return ""

    def _extract_quoted_post(self, item: Element) -> str:
        """A quoted post is an embedded post card nested in this one."""
        embed = item.query_selector(_POST_ITEM)
        if embed is None:
            return ""
        handle = self._handle(embed)
        display_name = self._display_name(embed)
        text_div = embed.query_selector('div[data-word-wrap="1"]')
        return build_quoted_post(
            content=self._clean_text(text_div) if text_div is not None else "",
            author=f"{display_name} @{handle}" if display_name else f"@{handle}",
        )

    def _description(self, item: Element) -> str:
        text_div = item.query_selector('div[data-word-wrap="1"]')
        if text_div is None:
            return ""
        text = _BIDI_MARKS.replace(text_div.text_content, "")
        return _SPACES.replace(slice_utf16(trim(text), 140), " ")
