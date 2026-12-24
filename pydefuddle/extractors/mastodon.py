"""Port of upstream ``src/extractors/mastodon.ts``."""

from typing import Any

from pydefuddle._date import iso_day
from pydefuddle._js import js_re, slice_utf16, trim
from pydefuddle._url import InvalidURL, parse_url
from pydefuddle.dom import Document, Element
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.extractors._comments import CommentData, build_comment_tree, build_content_html
from pydefuddle.utils.dom import escape_html

_SPACES = js_re(r"/\s+/g")


def _text(el: Element | None) -> str:
    return trim(el.text_content) if el is not None else ""


class MastodonExtractor(BaseExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self.main_post = document.query_selector(".detailed-status__wrapper")
        wrappers = document.query_selector_all(".status__wrapper")
        self.reply_statuses = [w for w in wrappers if w.query_selector(".status[data-id]") is not None]

    def can_extract(self) -> bool:
        if self.main_post is None:
            return False
        if self.document.get_element_by_id("mastodon") is not None:
            return True
        initial_state = self.document.query_selector("script#initial-state")
        if initial_state is not None:
            text = initial_state.text_content
            if "mastodon/mastodon" in text or '"mastodon"' in text:
                return True
        links = self.document.query_selector_all('link[rel="stylesheet"]')
        return any("mastodon" in (link.get_attribute("href") or "") for link in links)

    def extract(self) -> ExtractorResult:
        main_post = self.main_post
        assert main_post is not None
        main_full_handle = self._full_handle(main_post)
        main_handle = main_full_handle.split("@")[0]
        display_name = self._display_name(main_post)

        # Consecutive self-replies at the start form the thread.
        thread_items: list[Element] = []
        reply_items: list[Element] = []
        thread_ended = False
        for status in self.reply_statuses:
            handle = self._full_handle(status).split("@")[0]
            if not thread_ended and main_handle and handle == main_handle:
                thread_items.append(status)
            else:
                thread_ended = True
                reply_items.append(status)

        parts = [self._post_content(main_post), *(self._post_content(item) for item in thread_items)]
        post_content = "\n<hr>\n".join(part for part in parts if part)

        comments = self._extract_comments(reply_items) if self.options.include_replies is not False else ""

        author = display_name or f"@{main_full_handle}"
        published = self._published_date()
        site_name = ""
        meta = self.document.query_selector('meta[property="og:site_name"]')
        if meta is not None:
            site_name = meta.get_attribute("content") or ""
        variables = {
            "title": self.post_title(author, site_name or "Mastodon"),
            "author": author,
            "site": site_name or "Mastodon",
            "description": self._description(),
        }
        if published:
            variables["published"] = published
        return ExtractorResult(content_html=build_content_html("mastodon", post_content, comments), variables=variables)

    def _full_handle(self, container: Element) -> str:
        account = container.query_selector(".display-name__account")
        return trim(account.text_content if account is not None else "").removeprefix("@")

    def _display_name(self, container: Element) -> str:
        name = container.query_selector(".display-name__html")
        if name is None:
            return ""
        clone = name.clone_node(True)
        assert isinstance(clone, Element)
        self._replace_emoji_images(clone)
        return trim(clone.text_content)

    def _reply_date(self, wrapper: Element) -> str:
        time = wrapper.query_selector("time[datetime]")
        return iso_day(time.get_attribute("datetime") or "") if time is not None else ""

    def _reply_permalink(self, wrapper: Element) -> str:
        link = wrapper.query_selector("a.status__relative-time[href]")
        href = link.get_attribute("href") if link is not None else None
        if not href:
            return ""
        try:
            return href if href.startswith("http") else parse_url(self.url).origin + href
        except InvalidURL:
            return href

    def _published_date(self) -> str:
        meta = self.document.query_selector('meta[property="og:published_time"]')
        if meta is not None:
            published = iso_day(meta.get_attribute("content") or "")
            if published:
                return published
        if self.main_post is not None:
            time = self.main_post.query_selector("time[datetime]")
            if time is not None:
                return iso_day(time.get_attribute("datetime") or "")
        return ""

    def _description(self) -> str:
        if self.main_post is None:
            return ""
        text_el = self.main_post.query_selector(".status__content__text")
        if text_el is None:
            return ""
        return _SPACES.replace(slice_utf16(trim(text_el.text_content), 140), " ")

    def _post_content(self, container: Element) -> str:
        parts = [
            self._text_content(container.query_selector(".status__content")),
            self._extract_images(container),
            self._extract_link_card(container),
        ]
        return "\n".join(part for part in parts if part)

    def _text_content(self, content_el: Element | None) -> str:
        if content_el is None:
            return ""
        text_el = content_el.query_selector(".status__content__text")
        if text_el is None:
            return ""
        clone = text_el.clone_node(True)
        assert isinstance(clone, Element)
        self._replace_emoji_images(clone)

        # Mastodon hides parts of a displayed URL in invisible spans.
        for el in clone.query_selector_all("span.invisible"):
            el.remove()
        for el in clone.query_selector_all("span"):
            el.replace_with(*el.child_nodes)
        return trim(clone.inner_html or clone.text_content)

    def _replace_emoji_images(self, container: Element) -> None:
        """Replace emoji ``<img>`` tags with their alt text, a Unicode emoji or a ``:shortcode:``."""
        for img in container.query_selector_all("img.emojione"):
            alt = img.get_attribute("alt") or ""
            if alt:
                assert img.owner_document is not None
                img.replace_with(img.owner_document.create_text_node(alt))
            else:
                img.remove()

    def _extract_images(self, container: Element) -> str:
        gallery = container.query_selector(".media-gallery")
        if gallery is None:
            return ""
        images = []
        for link in gallery.query_selector_all(".media-gallery__item-thumbnail"):
            href = link.get_attribute("href") or ""
            img = link.query_selector("img")
            alt = (img.get_attribute("alt") or "") if img is not None else ""
            if href:
                images.append(f'<img src="{escape_html(href)}" alt="{escape_html(alt)}" />')
        return "\n".join(images)

    def _extract_link_card(self, container: Element) -> str:
        card = container.query_selector("a.status-card[href]")
        if card is None:
            return ""
        href = card.get_attribute("href") or ""
        title = _text(card.query_selector(".status-card__title"))
        description = _text(card.query_selector(".status-card__description"))
        img = card.query_selector(".status-card__image-image")
        if not title and not href:
            return ""

        html = ""
        if img is not None:
            src = img.get_attribute("src") or ""
            if src:
                html += (
                    f'<a href="{escape_html(href)}"><img src="{escape_html(src)}" alt="{escape_html(title)}" /></a>\n'
                )
        html += f'<p><a href="{escape_html(href)}">{escape_html(title or href)}</a></p>'
        if description:
            html += f"\n<p>{escape_html(description)}</p>"
        return html

    def _extract_comments(self, reply_items: list[Element]) -> str:
        if not reply_items:
            return ""
        depth = 0
        comments = []
        for index, wrapper in enumerate(reply_items):
            # A status marked first in the thread starts a new top-level reply.
            if wrapper.query_selector(".status--first-in-thread") is not None or index == 0:
                depth = 0
            else:
                depth += 1
            handle = self._full_handle(wrapper)
            display_name = self._display_name(wrapper)
            comments.append(
                CommentData(
                    author=f"{display_name} @{handle}" if display_name else f"@{handle}",
                    date=self._reply_date(wrapper),
                    content=self._post_content(wrapper),
                    depth=depth,
                    url=self._reply_permalink(wrapper),
                )
            )
        return build_comment_tree(comments)
