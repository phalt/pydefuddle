"""Port of upstream ``src/extractors/reddit.ts``."""

import asyncio
import math
import re
import time
from dataclasses import dataclass, replace
from typing import Any

from pydefuddle._date import parse_date, to_iso_string
from pydefuddle._js import JsRegExp, js_re, parse_int, slice_utf16, trim
from pydefuddle._url import InvalidURL, parse_url
from pydefuddle.dom import Document, Element, Node, parse_document
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.extractors._comments import CommentData, build_comment_tree, build_content_html
from pydefuddle.utils.dom import parse_html

_REQUEST_CACHE_TTL = 60.0
_REQUEST_ERROR_TTL = 5.0
_REQUEST_TIMEOUT = 10.0
# One parse touches two URLs, so this holds a handful of concurrent parses. Without a bound the
# map would grow with traffic, and each entry keeps a whole response body.
_MAX_CACHE_ENTRIES = 16

# Reddit rejects a request with an empty User-Agent outright, and asks scripts to identify
# themselves.
_USER_AGENT = "defuddle (+https://defuddle.md)"

_XML_ENTITIES = {"&lt;": "<", "&gt;": ">", "&quot;": '"', "&apos;": "'", "&amp;": "&"}
_XML_ENTITY = js_re(r"/&(?:lt|gt|quot|apos|amp|#(\d+)|#x([0-9a-fA-F]+));/g")
_LOGIN_PATH = js_re(r"/^\/login\/?$/")
_TRAILING_SLASHES = js_re(r"/\/+$/")
_COMMENTS_PAGE = js_re(r"/\/r\/.+\/comments\//")
_SUBREDDIT = js_re(r"/\/r\/([^/]+)/")
_FEED_ID = js_re(r"/<id>([\s\S]*?)<\/id>/")
_FEED_AUTHOR = js_re(r"/<author>[\s\S]*?<name>([\s\S]*?)<\/name>/")
_FEED_TITLE = js_re(r"/<title>([\s\S]*?)<\/title>/")
_FEED_UPDATED = js_re(r"/<updated>([\s\S]*?)<\/updated>/")
_FEED_LINK = js_re(r"""/<link[^>]*href="([^"]*)"/""")
_FEED_CONTENT = js_re(r"/<content[^>]*>([\s\S]*?)<\/content>/")
_USER_PREFIX = js_re(r"/^\/u\//")
_SPACES = js_re(r"/\s+/g")


@dataclass
class _FeedEntry:
    id: str
    author: str
    title: str
    date: str
    url: str
    content: str


@dataclass
class _FetchedPage:
    ok: bool
    status: int
    url: str
    text: str


@dataclass
class _CacheEntry:
    expires: float
    page: "asyncio.Task[_FetchedPage]"


_request_cache: dict[str, _CacheEntry] = {}


def _is_login_wall(final_url: str) -> bool:
    """An anonymous request to old.reddit.com is redirected to /login/.

    The redirect is followed, so the login page arrives as a 200 and only its final URL tells it
    apart. That URL comes from the caller's fetch, so it can be absent or unparsable.
    """
    try:
        return _LOGIN_PATH.test(parse_url(final_url).pathname)
    except InvalidURL:
        return False


def _decode_xml_entities(value: str) -> str:
    """Decode the XML entities Atom uses to escape markup.

    One pass, so an escaped entity in the source (``&amp;lt;``) decodes to ``&lt;`` rather than
    ``<``. Markup goes on to be parsed as HTML, but a plain field such as a title is used as it
    is, so numeric references are resolved here too.
    """

    def decode(m: re.Match[str]) -> str:
        if m[1] or m[2]:
            return chr(int(m[1], 10) if m[1] else int(m[2], 16))
        return _XML_ENTITIES.get(m[0], m[0])

    return _XML_ENTITY.replace(value, decode)


class RedditExtractor(BaseExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self.shreddit_post = document.query_selector("shreddit-post")
        self.is_old_reddit = document.query_selector(".thing.link") is not None

    def can_extract(self) -> bool:
        return self.shreddit_post is not None or self.is_old_reddit

    def can_extract_async(self) -> bool:
        return self._is_comments_page() and not self.is_old_reddit

    def prefers_async(self) -> bool:
        # Fetch the full content, comments included, from old.reddit.com, and fall back to the
        # Atom feed. A real browser reads the rendered DOM instead, because both are CORS-blocked
        # from www.reddit.com.
        return self._is_comments_page() and not self.is_old_reddit

    def _is_comments_page(self) -> bool:
        return _COMMENTS_PAGE.test(self.url)

    async def extract_async(self) -> ExtractorResult:
        # old.reddit.com carries the scores and the reply nesting that the public feed does not,
        # so it stays the preferred source. An anonymous client now gets a login wall there, but a
        # caller injecting authenticated cookies through options.fetch still reaches the real
        # page, so try it and fall through to the feed when it fails.
        from_old_reddit = await self._try_old_reddit()
        if from_old_reddit is not None:
            return from_old_reddit
        return await self._extract_from_feed()

    async def _try_old_reddit(self) -> ExtractorResult | None:
        old_url = replace(parse_url(self.url), hostname="old.reddit.com").href
        try:
            response = await self._request(old_url, "text/html,application/xhtml+xml")
        except Exception:
            return None
        if not response.ok or _is_login_wall(response.url):
            return None

        doc = parse_document(response.text)
        # A login page reached through a redirect still has no post.
        return self._extract_old_reddit(doc) if doc.query_selector(".thing.link") is not None else None

    async def _extract_from_feed(self) -> ExtractorResult:
        """Reddit's Atom feed is the only unauthenticated source still serving post content.

        It is flat and score-less, so the output is thinner than the old.reddit DOM, but it is the
        difference between a post and an error.
        """
        parsed = parse_url(self.url)
        path = _TRAILING_SLASHES.replace(parsed.pathname, "") + "/.rss"
        feed_url = replace(parsed, hostname="www.reddit.com", path=tuple(path.split("/")[1:]))

        response = await self._request(feed_url.href, "application/atom+xml, application/rss+xml, application/xml")
        if not response.ok:
            # 429 is Reddit throttling the feed, which it does aggressively; 403 is the
            # network-policy block that datacenter IPs receive.
            raise RuntimeError(f"Failed to fetch {feed_url.hostname}: {response.status}")

        return self._extract_feed(response.text)

    async def _request(self, url: str, accept: str) -> _FetchedPage:
        """Fetch through a short-lived cache.

        One user-facing parse reaches this extractor several times: the CLI and the worker both
        reparse the page when the first pass yields nothing, and parse_async tries a preferred and
        a general finder. Reddit throttles the feed to roughly one request per half-minute, so
        without this the retries guarantee the 429 they are retrying against.

        The cache is keyed by URL alone, so it is bypassed when the caller supplies its own fetch:
        otherwise an authenticated response and an anonymous one could be served to each other.
        """
        if self.options.fetch is not None:
            return await self._send(url, accept)

        loop = asyncio.get_running_loop()
        now = time.monotonic()
        cached = _request_cache.get(url)
        # A request started in an event loop that has since closed cannot be awaited again.
        if cached is not None and cached.expires > now and cached.page.get_loop() is loop:
            return await asyncio.shield(cached.page)
        _request_cache.pop(url, None)

        entry = _CacheEntry(now + _REQUEST_CACHE_TTL, loop.create_task(self._send(url, accept)))
        _request_cache[url] = entry
        while len(_request_cache) > _MAX_CACHE_ENTRIES:
            del _request_cache[next(iter(_request_cache))]

        try:
            return await asyncio.shield(entry.page)
        except Exception:
            # A failed request is cached only long enough to absorb the retry burst, so a
            # transient error does not stick to a long-lived process.
            entry.expires = time.monotonic() + _REQUEST_ERROR_TTL
            raise

    async def _send(self, url: str, accept: str) -> _FetchedPage:
        response = await self.fetch(
            url,
            headers={"User-Agent": _USER_AGENT, "Accept": accept},
            # Without a deadline a hung connection pins this extractor, and with it the whole
            # source document, for as long as the socket lives.
            timeout=_REQUEST_TIMEOUT,
        )
        # The login wall is a full page that no caller reads, so leave its body behind.
        final_url = response.url or url
        wanted = response.ok and not _is_login_wall(final_url)
        return _FetchedPage(response.ok, response.status, final_url, response.text if wanted else "")

    def _extract_feed(self, xml: str) -> ExtractorResult:
        include_replies = self.options.include_replies is not False
        # Building an entry parses and reserializes its body, so discard the ones this parse does
        # not want before paying for them.
        entries = [
            self._parse_feed_entry(entry)
            for entry in xml.split("<entry>")[1:]
            if (feed_id := _field(entry, _FEED_ID)).startswith("t3_") or (include_replies and feed_id.startswith("t1_"))
        ]

        post = next((entry for entry in entries if entry.id.startswith("t3_")), None)
        comments = build_comment_tree(
            [
                CommentData(
                    author=entry.author,
                    date=entry.date,
                    content=entry.content,
                    # The feed carries no parent links, so a reply cannot be nested the way the
                    # old.reddit DOM allows.
                    depth=0,
                    url=entry.url,
                )
                for entry in entries
                if entry.id.startswith("t1_")
            ]
        )
        return self._build_result(
            post.content if post is not None else "",
            comments,
            post.title if post is not None else "",
            post.author if post is not None else "",
            self._subreddit(),
        )

    def _parse_feed_entry(self, entry: str) -> _FeedEntry:
        return _FeedEntry(
            id=_field(entry, _FEED_ID),
            author=_USER_PREFIX.replace(_decode_xml_entities(_field(entry, _FEED_AUTHOR)), ""),
            title=_decode_xml_entities(_field(entry, _FEED_TITLE)),
            date=_field(entry, _FEED_UPDATED).split("T")[0],
            url=_decode_xml_entities(_field(entry, _FEED_LINK)),
            content=self._feed_content_html(_field(entry, _FEED_CONTENT)),
        )

    def _feed_content_html(self, escaped: str) -> str:
        """A feed entry body is HTML escaped into the XML, and wraps the real content in the same
        ``div.md`` the old.reddit DOM uses, so unwrap it to match."""
        if not escaped:
            return ""
        container = self.document.create_element("div")
        container.append_child(parse_html(self.document, _decode_xml_entities(escaped)))
        body = container.query_selector(".md")
        return (body or container).inner_html

    def extract(self) -> ExtractorResult:
        if self.is_old_reddit:
            return self._extract_old_reddit(self.document)

        title = self.document.query_selector("h1")
        post_content = self._post_content()
        # Comments already in the DOM. A browser renders them with JavaScript, so server-side HTML
        # has none and the thread comes out empty there.
        comments = self._extract_comments() if self.options.include_replies is not False else ""
        # When the content is empty, a link or image post with no body and no rendered comments,
        # parse_async falls through to extract_async, which tries old.reddit.com and then the feed.
        return self._build_result(
            post_content,
            comments,
            trim(title.text_content) if title is not None else "",
            (self.shreddit_post.get_attribute("author") or "") if self.shreddit_post is not None else "",
            self._subreddit(),
        )

    def _build_result(
        self,
        post_body: str,
        comments: str,
        title: str,
        author: str,
        subreddit: str,
    ) -> ExtractorResult:
        """Every source, the rendered DOM, old.reddit.com and the feed, differs only in where the
        title, the author and the body come from, so they share one result shape."""
        return ExtractorResult(
            content_html=build_content_html("reddit", post_body, comments),
            variables={
                "title": title,
                "author": author,
                "site": f"r/{subreddit}",
                "description": self._description(post_body),
            },
        )

    def _extract_old_reddit(self, root: Document | Element) -> ExtractorResult:
        thing_link = root.query_selector(".thing.link")
        title = thing_link.query_selector("a.title") if thing_link is not None else None
        post_body = thing_link.query_selector(".usertext-body .md") if thing_link is not None else None

        comments = ""
        if self.options.include_replies is not False:
            comment_area = root.query_selector(".commentarea .sitetable")
            comments = build_comment_tree(_old_reddit_comments(comment_area) if comment_area is not None else [])

        return self._build_result(
            post_body.inner_html if post_body is not None else "",
            comments,
            trim(title.text_content) if title is not None else "",
            _attr(thing_link, "data-author"),
            _attr(thing_link, "data-subreddit"),
        )

    def _post_content(self) -> str:
        if self.shreddit_post is None:
            return ""
        text_body = self.shreddit_post.query_selector('[slot="text-body"]')
        media_body = self.shreddit_post.query_selector("#post-image")
        return (text_body.inner_html if text_body is not None else "") + (
            media_body.outer_html if media_body is not None else ""
        )

    def _extract_comments(self) -> str:
        comments = []
        for comment in self.document.query_selector_all("shreddit-comment"):
            content = comment.query_selector('[slot="comment"]')
            permalink = _attr(comment, "permalink")
            timestamp = _attr(comment, "created") or _attr(comment.query_selector("time"), "datetime")
            depth = parse_int(_attr(comment, "depth") or "0")
            comments.append(
                CommentData(
                    author=_attr(comment, "author"),
                    date=_iso_date(timestamp) if timestamp else "",
                    content=content.inner_html if content is not None else "",
                    depth=depth if depth is not None else math.nan,
                    score=f"{_attr(comment, 'score') or '0'} points",
                    url=f"https://reddit.com{permalink}" if permalink else "",
                )
            )
        return build_comment_tree(comments)

    def _subreddit(self) -> str:
        m = _SUBREDDIT.match(self.url)
        return m[1] if m else ""

    def _description(self, post_content: str) -> str:
        if not post_content:
            return ""
        container = self.document.create_element("div")
        container.append_child(parse_html(self.document, post_content))
        return _SPACES.replace(slice_utf16(trim(container.text_content), 140), " ")


def _attr(el: Element | None, name: str) -> str:
    return (el.get_attribute(name) or "") if el is not None else ""


def _field(entry: str, pattern: JsRegExp) -> str:
    m = pattern.match(entry)
    return trim(m[1] if m else "")


def _iso_date(timestamp: str) -> str:
    """``new Date(timestamp).toISOString().split('T')[0]``, for a non-empty timestamp."""
    date = parse_date(timestamp)
    if date is None:
        raise ValueError(f"Invalid time value: {timestamp}")
    return to_iso_string(date).split("T")[0]


def _old_reddit_comments(container: Node, depth: int = 0) -> list[CommentData]:
    comments: list[CommentData] = []
    for comment in container.query_selector_all(":scope > .thing.comment"):
        permalink = _attr(comment, "data-permalink")
        datetime = _attr(comment.query_selector(".entry .tagline time[datetime]"), "datetime")
        body = comment.query_selector(".entry .usertext-body .md")
        score = comment.query_selector(".entry .tagline .score.unvoted")
        comments.append(
            CommentData(
                author=_attr(comment, "data-author"),
                date=_iso_date(datetime) if datetime else "",
                content=body.inner_html if body is not None else "",
                depth=depth,
                score=trim(score.text_content) if score is not None else "",
                url=f"https://reddit.com{permalink}" if permalink else "",
            )
        )
        child = comment.query_selector(".child > .sitetable")
        if child is not None:
            comments += _old_reddit_comments(child, depth + 1)
    return comments
