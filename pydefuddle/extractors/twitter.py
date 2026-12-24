"""Port of upstream ``src/extractors/twitter.ts``."""

import math
from dataclasses import dataclass
from typing import Any

from pydefuddle._date import from_timestamp, parse_date, to_iso_string
from pydefuddle._js import js_re, slice_utf16, trim
from pydefuddle._url import InvalidURL, parse_url
from pydefuddle.dom import Document, Element
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.extractors._comments import CommentData, build_comment_tree, build_content_html, build_quoted_post
from pydefuddle.utils.dom import escape_html, parse_html

_TWEET = 'article[data-testid="tweet"]'
_EMBEDDED_POST = '[data-slot="embedded-tweet-frame"]'
# X routes that are not profiles, so /<name> in these cases is not a handle.
_RESERVED_PATHS = frozenset(
    ["i", "home", "explore", "search", "notifications", "messages", "settings", "compose", "hashtag", "intent"]
)

_STATUS_PATH = js_re(r"/^(?:https?:\/\/(?:www\.)?(?:x|twitter)\.com)?\/(\w{1,15})\/status\/(\d+)\/?(?:[?#]|$)/")
_HANDLE_TEXT = js_re(r"/^@\w{1,15}$/")
_PROFILE_PATH = js_re(r"/^(?:https?:\/\/[^/]+)?\/(\w{1,15})(?:\/|$)/")
_ANY_HANDLE = js_re(r"/@(\w{1,15})/")
_IMAGE_NAME = js_re(r"/&name=\w+$/")
_NEWLINE = js_re(r"/\n/")
_SPACES = js_re(r"/\s+/g")


def _iso_date(text: str) -> str:
    """``new Date(text).toISOString().split('T')[0]``, which throws for an invalid date."""
    date = parse_date(text)
    if date is None:
        raise ValueError(f"invalid date: {text!r}")
    return to_iso_string(date)[:10]


@dataclass
class _StatusLink:
    href: str
    handle: str
    id: str


@dataclass
class _UserInfo:
    full_name: str = ""
    handle: str = ""
    date: str = ""
    permalink: str = ""


class TwitterExtractor(BaseExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self.main_tweet: Element | None = None
        self.thread_tweets: list[Element] = []
        self.reply_tweets: list[Element] = []
        self.reply_depths: list[int] = []

        legacy = document.query_selector(_TWEET) is not None
        self._classify_entries(self._legacy_entries() if legacy else self._conversation_entries())

        # A markup change must never yield nothing: a bare post beats falling through to the
        # generic extractor, which produces unusable output.
        if self.main_tweet is None:
            top = self._top_level_posts()
            self.main_tweet = document.query_selector(_TWEET) if legacy else (top[0] if top else None)

    def _legacy_entries(self) -> list[Element | None]:
        """Tweets in timeline order, with ``None`` where a cell holds no tweet."""
        return [cell.query_selector(_TWEET) for cell in self._conversation_cells()]

    def _top_level_posts(self) -> list[Element]:
        """Posts that aren't quoted inside another post, in the X redesign of November 2026."""
        posts = []
        for article in self.document.query_selector_all("article"):
            parent = article.parent_element
            if parent is not None and parent.closest("article") is not None:
                continue
            if self._status_link(article) is not None:
                posts.append(article)
        return posts

    def _conversation_entries(self) -> list[Element | None]:
        """Posts in the redesigned X, with ``None`` between list items.

        The conversation is one list with an item per entry, and a reply chain shares an item.
        A server-rendered page keeps the list in a hidden element until it hydrates, so the list
        is found through its posts.
        """
        posts = self._top_level_posts()
        list_el = None
        for post in posts:
            item = post.closest("li")
            if item is not None and item.parent_element is not None:
                list_el = item.parent_element
                break
        if list_el is None:
            return list(posts[:1])

        entries: list[Element | None] = []
        for item in list_el.children:
            item_posts = [post for post in posts if item.contains(post)]
            if not item_posts and entries and item.query_selector("h2") is not None:
                break
            entries += [*item_posts, None]
        return entries

    def _conversation_cells(self) -> list[Element]:
        """Conversation cells in document order, stopping at X's "Discover more" and similar sections.

        The query holds the cells and the boundary candidates together, so document order comes
        from the query itself. Anything before the first cell is a header, not a boundary: X renders
        a "Post" heading above the timeline and wraps the conversation in a ``<section>``.
        """
        cells = []
        for el in self.document.query_selector_all('[data-testid="cellInnerDiv"], section, h2'):
            if el.get_attribute("data-testid") == "cellInnerDiv":
                cells.append(el)
            elif cells and el.closest(_TWEET) is None:
                # A heading inside a tweet belongs to that tweet, not to a boundary.
                break
        return cells

    def _classify_entries(self, entries: list[Element | None]) -> None:
        """Pick out the main tweet, the author's own thread after it, and then the replies."""
        main_handle = ""
        thread_ended = False
        last_was_tweet = False
        depth = 0

        for article in entries:
            if article is None:
                last_was_tweet = False
                continue

            if self.main_tweet is None:
                self.main_tweet = article
                main_handle = self._handle(article)
                last_was_tweet = True
                continue

            handle = self._handle(article)
            # Until the thread ends, a self-reply by the main author is part of the post.
            if not thread_ended and handle and handle == main_handle:
                self.thread_tweets.append(article)
                last_was_tweet = True
                continue

            # The first tweet by a different person ends the thread.
            thread_ended = True
            depth = depth + 1 if last_was_tweet else 0
            self.reply_tweets.append(article)
            self.reply_depths.append(depth)
            last_was_tweet = True

    def can_extract(self) -> bool:
        return self.main_tweet is not None

    def extract(self) -> ExtractorResult:
        parts = [self._tweet_content(self.main_tweet)]
        parts += [self._tweet_content(tweet) for tweet in self.thread_tweets]
        post_content = "\n<hr>\n".join(parts)

        comments = self._extract_comments() if self.options.include_replies is not False else ""
        assert self.main_tweet is not None
        author = self._tweet_author()
        return ExtractorResult(
            content_html=build_content_html("twitter", post_content, comments),
            variables={
                "title": self.post_title(author, "X"),
                "author": author,
                "site": "X (Twitter)",
                "description": self._create_description(self.main_tweet),
            },
        )

    def _extract_comments(self) -> str:
        if not self.reply_tweets:
            return ""
        comments = []
        for tweet, depth in zip(self.reply_tweets, self.reply_depths):
            user = self._user_info(tweet)
            comments.append(
                CommentData(
                    author=f"{user.full_name} {user.handle}" if user.full_name else user.handle,
                    date=user.date,
                    content=self._tweet_content(tweet),
                    depth=depth,
                    url=user.permalink,
                )
            )
        return build_comment_tree(comments)

    def _own(self, root: Element, selector: str) -> list[Element]:
        """Matches of ``selector`` in ``root`` that aren't inside a quoted post."""
        own = []
        for el in root.query_selector_all(selector):
            parent = el.parent_element
            scope = parent.closest(f"article, {_EMBEDDED_POST}") if parent is not None else None
            if scope is None or scope is root or not root.contains(scope):
                own.append(el)
        return own

    def _status_link(self, tweet: Element) -> _StatusLink | None:
        """The post's own permalink, which also gives its author and ID."""
        for link in self._own(tweet, "a[href]"):
            href = link.get_attribute("href") or ""
            match = _STATUS_PATH.match(href)
            if match:
                return _StatusLink(href, match[1], match[2])
        return None

    def _tweet_text_element(self, tweet: Element) -> Element | None:
        text_el = tweet.query_selector('[data-testid="tweetText"]')
        if text_el is not None:
            return text_el
        own = self._own(tweet, 'div[dir="auto"][lang]')
        return own[0] if own else None

    def _snowflake_date(self, post_id: str) -> str:
        """Post IDs since November 2010 encode the time they were created."""
        if len(post_id) < 15:
            return ""
        time = math.floor(float(post_id) / 4194304) + 1288834974657
        return to_iso_string(from_timestamp(time / 1000))[:10]

    def _handle(self, tweet: Element) -> str:
        """The @handle for a tweet.

        Tried in order: link text starting with "@", the profile path in a link href, then any
        "@name" in the name block's text, because a quoted tweet renders the handle as plain text.
        """
        name_element = tweet.query_selector('[data-testid="User-Name"]')
        if name_element is None:
            status = self._status_link(tweet)
            return f"@{status.handle}" if status is not None else ""

        links = name_element.query_selector_all("a")
        for link in links:
            text = trim(link.text_content)
            if _HANDLE_TEXT.test(text):
                return text

        for link in links:
            match = _PROFILE_PATH.match(link.get_attribute("href") or "")
            if match and match[1].lower() not in _RESERVED_PATHS:
                return f"@{match[1]}"

        match = _ANY_HANDLE.match(name_element.text_content)
        return f"@{match[1]}" if match else ""

    def _format_tweet_text(self, text: str) -> str:
        if not text:
            return ""
        temp = self.document.create_element("div")
        temp.append_child(parse_html(self.document, text))

        # Links become plain text with their @ handles.
        for link in temp.query_selector_all("a"):
            link.replace_with(trim(link.text_content))

        # Spans and divs go, their content stays.
        for element in temp.query_selector_all("span, div"):
            element.replace_with(*element.child_nodes)

        paragraphs = [line for line in (trim(line) for line in temp.inner_html.split("\n")) if line]
        return "\n".join(f"<p>{p}</p>" for p in paragraphs)

    def _replace_emoji_images(self, container: Element) -> None:
        for img in container.query_selector_all('img[src*="/emoji/"]'):
            alt_text = img.get_attribute("alt")
            if alt_text:
                img.replace_with(alt_text)

    def _find_quoted_tweet(self, tweet: Element) -> Element | None:
        embedded = self._own(tweet, _EMBEDDED_POST)
        if embedded:
            return embedded[0]

        labelled = tweet.query_selector('[aria-labelledby*="id__"]')
        name = labelled.query_selector('[data-testid="User-Name"]') if labelled is not None else None
        return name.closest('[aria-labelledby*="id__"]') if name is not None else None

    def _tweet_content(self, tweet: Element | None) -> str:
        if tweet is None:
            return ""
        clone = tweet.clone_node(True)
        assert isinstance(clone, Element)
        self._replace_emoji_images(clone)
        text_el = self._tweet_text_element(clone)
        formatted_text = self._format_tweet_text(text_el.inner_html if text_el is not None else "")

        quoted_tweet = self._find_quoted_tweet(tweet)
        images = self._extract_images(tweet, quoted_tweet)
        quoted_html = self._extract_quoted_tweet(quoted_tweet) if quoted_tweet is not None else ""
        card_link = self._extract_card(tweet)

        html = formatted_text
        if images:
            html += "\n" + "\n".join(images)
        if card_link:
            html += f"\n{card_link}"
        if quoted_html:
            html += f"\n{quoted_html}"
        return html

    def _extract_quoted_tweet(self, quoted_tweet: Element) -> str:
        if quoted_tweet.matches(_EMBEDDED_POST):
            quoted_tweet = quoted_tweet.query_selector("article") or quoted_tweet

        clone = quoted_tweet.clone_node(True)
        assert isinstance(clone, Element)
        self._replace_emoji_images(clone)
        text_el = self._tweet_text_element(clone)
        formatted_text = self._format_tweet_text(text_el.inner_html if text_el is not None else "")
        user = self._user_info(quoted_tweet)
        images = self._extract_images(quoted_tweet, None)

        content = formatted_text
        if images:
            content += "\n" + "\n".join(images)
        return build_quoted_post(
            content=content,
            author=f"{user.full_name} {user.handle}" if user.full_name else user.handle,
            date=user.date,
        )

    def _user_info(self, tweet: Element) -> _UserInfo:
        name_element = tweet.query_selector('[data-testid="User-Name"]')
        if name_element is None:
            return self._redesign_user_info(tweet)

        handle = self._handle(tweet)

        # The display name is the first link that is neither the handle nor the timestamp. A quoted
        # tweet renders no links, so fall back to the first child ([0] is the display name).
        links = name_element.query_selector_all("a")
        names = ("" if link.query_selector("time") is not None else trim(link.text_content) for link in links)
        full_name = next((text for text in names if text and text != handle and not text.startswith("@")), "")
        if not full_name:
            children = name_element.children
            first = trim(children[0].text_content) if children else ""
            if first and not first.startswith("@"):
                full_name = first

        timestamp = tweet.query_selector("time")
        datetime_attr = (timestamp.get_attribute("datetime") or "") if timestamp is not None else ""
        anchor = timestamp.closest("a") if timestamp is not None else None
        return _UserInfo(
            full_name=full_name,
            handle=handle,
            date=_iso_date(datetime_attr) if datetime_attr else "",
            permalink=self._anchor_href(anchor) if anchor is not None else "",
        )

    def _redesign_user_info(self, tweet: Element) -> _UserInfo:
        """The display name is the profile link that isn't the avatar or the @handle."""
        status = self._status_link(tweet)
        if status is None:
            return _UserInfo()

        profile_path = f"/{status.handle}".lower()
        names = (
            trim(link.text_content)
            for link in self._own(tweet, "a[href]")
            if (link.get_attribute("href") or "").lower() == profile_path
        )
        return _UserInfo(
            full_name=next((text for text in names if text and not text.startswith("@")), ""),
            handle=f"@{status.handle}",
            date=self._snowflake_date(status.id),
            permalink=parse_url(status.href, self.url).href,
        )

    def _anchor_href(self, anchor: Element) -> str:
        """``anchor.href``, which resolves the attribute against the page."""
        href = anchor.get_attribute("href")
        if href is None:
            return ""
        try:
            return parse_url(href, self.document.url or "about:blank").href
        except InvalidURL:
            return href

    def _extract_images(self, tweet: Element, quoted_tweet: Element | None) -> list[str]:
        images = []
        for selector in ('[data-testid="tweetPhoto"]', '[data-testid="tweet-image"]', 'img[src*="media"]'):
            for img in tweet.query_selector_all(selector):
                if quoted_tweet is not None and quoted_tweet.contains(img):
                    continue
                alt = img.get_attribute("alt")
                if img.tag_name.lower() != "img" or not alt:
                    continue
                src = _IMAGE_NAME.replace(img.get_attribute("src") or "", "&name=large")
                clean_alt = trim(_SPACES.replace(alt, " "))
                images.append(f'<img src="{escape_html(src)}" alt="{escape_html(clean_alt)}" />')
        return images

    def _extract_card(self, tweet: Element) -> str:
        card = tweet.query_selector('[data-testid="card.wrapper"]')
        if card is None:
            return ""
        card_link = card.query_selector("a[href]")
        if card_link is None:
            return ""
        href = card_link.get_attribute("href") or ""
        label = card_link.get_attribute("aria-label") or ""
        title = trim(_NEWLINE.split(label)[0]) or href
        return f'<p><a href="{escape_html(href)}">{escape_html(title)}</a></p>'

    def _tweet_author(self) -> str:
        assert self.main_tweet is not None
        handle = self._handle(self.main_tweet)
        return handle if handle.startswith("@") else f"@{handle}"

    def _create_description(self, tweet: Element | None) -> str:
        if tweet is None:
            return ""
        text_el = self._tweet_text_element(tweet)
        text = text_el.text_content if text_el is not None else ""
        return _SPACES.replace(slice_utf16(trim(text), 140), " ")
