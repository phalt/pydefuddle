"""Port of upstream ``src/extractors/x-oembed.ts``."""

from dataclasses import dataclass
from typing import Any

from pydefuddle._date import parse_date, to_iso_string
from pydefuddle._js import WHITESPACE, encode_uri_component, from_utf16, js_re, slice_utf16, trim, truthy, utf16
from pydefuddle.extractors._base import BaseExtractor, ExtractorResult
from pydefuddle.extractors._comments import build_content_html
from pydefuddle.utils.dom import escape_html, parse_html

FETCH_TIMEOUT = 4.0

_STATUS_OR_ARTICLE = js_re(r"/\/(status|article)\/\d+/")
_FX_TWITTER_URL = js_re(r"/\/([a-zA-Z0-9_][a-zA-Z0-9_]{0,14})\/(status|article)\/(\d+)/")
_HIGH_SURROGATE = js_re(r"/[\uD800-\uDBFF]/")
_PARAGRAPH_BREAK = js_re(r"/\n\n+/")
_TAGS = js_re(r"/<[^>]*>/g")
_SPACES = js_re(r"/\s+/g")
_CODE_FENCE = js_re(r"/^```(\w*)\n([\s\S]*?)\n?```$/")


def _member(obj: Any, key: str) -> Any:
    """``obj[key]`` as JavaScript reads it, which is undefined for anything but an object."""
    return obj.get(key) if isinstance(obj, dict) else None


def _handle(author: Any) -> str:
    """``@${author.screen_name}``, where a missing name and a null print their own names, as JavaScript does."""
    name = author.get("screen_name", "undefined")
    return "@null" if name is None else f"@{name}"


@dataclass
class _Marker:
    offset: int
    close: bool
    tag: str


class XOembedExtractor(BaseExtractor):
    def can_extract(self) -> bool:
        return False

    def can_extract_async(self) -> bool:
        return _STATUS_OR_ARTICLE.test(self.url)

    def prefers_async(self) -> bool:
        """Posts rendered in the page beat the single post that oEmbed and FxTwitter return.

        The page holds the whole thread and its replies, so defer to it even when the document is
        detached, as in a reader view. Only a server-side fetch of X's JavaScript shell has nothing
        to read.
        """
        return self.document.query_selector('article[data-testid="tweet"]') is None

    async def extract_async(self) -> ExtractorResult:
        # FxTwitter has the full text and the media, oEmbed truncates but is always there.
        return await self._try_extract_fx_twitter() or await self._extract_oembed()

    async def _extract_oembed(self) -> ExtractorResult:
        oembed_url = f"https://publish.twitter.com/oembed?url={encode_uri_component(self.url)}&omit_script=true"
        response = await self.fetch(oembed_url, timeout=FETCH_TIMEOUT)
        if not response.ok:
            raise RuntimeError(f"oEmbed request failed: {response.status}")
        data = response.json()

        # The oEmbed HTML holds a blockquote whose paragraphs are the text, and a link for the date.
        div = self.document.create_element("div")
        div.append_child(parse_html(self.document, data["html"]))
        blockquote = div.query_selector("blockquote")
        paragraphs = blockquote.query_selector_all("p") if blockquote is not None else []
        tweet_text = "\n".join(f"<p>{p.inner_html}</p>" for p in paragraphs)

        author_url = data.get("author_url")
        handle = f"@{author_url.split('/')[-1]}" if author_url else ""
        author = handle or data.get("author_name", "")
        description = _SPACES.replace(slice_utf16(trim(_TAGS.replace(tweet_text, "")), 140), " ")
        return ExtractorResult(
            content_html=build_content_html("twitter", tweet_text, ""),
            variables={
                "title": self.post_title(author, "X"),
                "author": author,
                "site": "X (Twitter)",
                "description": description,
            },
        )

    async def _try_extract_fx_twitter(self) -> ExtractorResult | None:
        match = _FX_TWITTER_URL.match(self.url)
        if not match:
            return None
        try:
            data = await self._fetch_fx_twitter(match[1], match[3])
            tweet = data.get("tweet")
            if truthy(_member(tweet, "article")):
                return self._build_article_result(data)
            if truthy(_member(tweet, "text")):
                return self._build_tweet_result(data)
            return None
        except Exception:
            return None

    async def _fetch_fx_twitter(self, username: str, post_id: str) -> Any:
        response = await self.fetch(
            f"https://api.fxtwitter.com/{username}/status/{post_id}",
            headers={"User-Agent": "Mozilla/5.0 (compatible; Defuddle/1.0; +https://defuddle.md)"},
            timeout=FETCH_TIMEOUT,
        )
        if not response.ok:
            raise RuntimeError(f"FxTwitter API request failed: {response.status}")
        return response.json()

    def _to_date_string(self, text: str | None) -> str | None:
        if not text:
            return None
        date = parse_date(text)
        return to_iso_string(date)[:10] if date else None

    def _build_article_result(self, data: Any) -> ExtractorResult:
        tweet = data["tweet"]
        article = tweet["article"]
        content = article["content"]
        media_entities = article.get("media_entities") or []
        content_html = self._render_article(
            content["blocks"], content["entityMap"], article.get("cover_media"), media_entities
        )
        published = self._to_date_string(article.get("created_at")) or self._to_date_string(tweet.get("created_at"))
        variables = {
            "title": article.get("title") or "",
            "author": _handle(tweet["author"]),
            "site": "X (Twitter)",
            "description": article.get("preview_text") or "",
        }
        if published:
            variables["published"] = published
        return ExtractorResult(content_html=content_html, variables=variables)

    def _build_tweet_result(self, data: Any) -> ExtractorResult:
        tweet = data["tweet"]
        handle = _handle(tweet["author"])
        content_html = build_content_html("twitter", self._render_tweet(tweet), "")
        published = self._to_date_string(tweet.get("created_at"))
        variables = {
            "title": self.post_title(handle, "X"),
            "author": handle,
            "site": "X (Twitter)",
            "description": _SPACES.replace(slice_utf16(trim(tweet.get("text") or ""), 140), " "),
        }
        if published:
            variables["published"] = published
        return ExtractorResult(content_html=content_html, variables=variables)

    def _code_point_to_utf16_index(self, text: str, code_point_index: int) -> int:
        """FxTwitter counts emoji as one code point, JavaScript string offsets count them as two."""
        index = 0
        counted = 0
        for char in text:
            if counted >= code_point_index:
                break
            index += 2 if ord(char) > 0xFFFF else 1
            counted += 1
        return index

    def _adjust_facet_indices(self, text: str, facets: list[Any]) -> list[Any]:
        """Move facet indices from code points to the UTF-16 units that JavaScript offsets use."""
        if not facets:
            return facets
        if not _HIGH_SURROGATE.test(utf16(text)):
            return facets
        return [
            {
                **facet,
                "indices": [
                    self._code_point_to_utf16_index(text, facet["indices"][0]),
                    self._code_point_to_utf16_index(text, facet["indices"][1]),
                ],
            }
            for facet in facets
        ]

    def _render_tweet(self, tweet: Any) -> str:
        raw_text = _member(tweet.get("raw_text"), "text") or tweet["text"]
        # FxTwitter strips pic.twitter.com links from the text, so media facet indices are stale.
        raw_facets = [f for f in (_member(tweet.get("raw_text"), "facets") or []) if f.get("type") != "media"]
        facets = self._adjust_facet_indices(raw_text, raw_facets)

        text = utf16(raw_text)
        offset = 0
        parts = []
        for paragraph in _PARAGRAPH_BREAK.split(text):
            start = text.find(paragraph, offset)
            end = start + len(paragraph)
            offset = end

            left_trimmed = paragraph.lstrip(WHITESPACE)
            is_blockquote = left_trimmed.startswith(">")
            if is_blockquote:
                body = left_trimmed[1:].lstrip(WHITESPACE)
                body_start = start + (len(paragraph) - len(left_trimmed)) + 1 + (len(left_trimmed) - 1 - len(body))
            else:
                body, body_start = paragraph, start

            with_breaks = self._apply_facets(body, body_start, end, facets).replace("\n", "<br>")
            if is_blockquote:
                parts.append(f"<blockquote><p>{with_breaks}</p></blockquote>")
            elif trim(with_breaks):
                parts.append(f"<p>{with_breaks}</p>")

        for photo in _member(tweet.get("media"), "photos") or []:
            parts.append(f'<img src="{escape_html(photo["url"])}" alt="">')
        return from_utf16("\n".join(parts))

    def _apply_markers(self, text: str, markers: list[_Marker]) -> str:
        if not markers:
            return escape_html(text)
        markers.sort(key=lambda marker: (marker.offset, not marker.close))

        result = ""
        position = 0
        for marker in markers:
            if marker.offset > position:
                result += escape_html(text[position : marker.offset])
            result += marker.tag
            position = marker.offset
        if position < len(text):
            result += escape_html(text[position:])
        return result

    def _apply_facets(self, text: str, text_start: int, text_end: int, facets: list[Any]) -> str:
        markers: list[_Marker] = []
        for facet in facets:
            facet_start, facet_end = facet["indices"][0], facet["indices"][1]
            if facet_end <= text_start or facet_start >= text_end:
                continue
            start = max(0, facet_start - text_start)
            end = min(len(text), facet_end - text_start)

            if facet.get("type") == "italic":
                markers += [_Marker(start, False, "<em>"), _Marker(end, True, "</em>")]
            elif facet.get("type") == "mention" and facet.get("text"):
                url = f"https://x.com/{escape_html(facet['text'])}"
                markers += [_Marker(start, False, f'<a href="{url}">'), _Marker(end, True, "</a>")]
            elif facet.get("type") == "url" and facet.get("original"):
                url = escape_html(facet["original"])
                markers += [_Marker(start, False, f'<a href="{url}">'), _Marker(end, True, "</a>")]
        return self._apply_markers(text, markers)

    def _render_article(
        self, blocks: list[Any], entity_map: list[Any], cover_media: Any, media_entities: list[Any]
    ) -> str:
        parts = []
        cover = _member(_member(cover_media, "media_info"), "original_img_url")
        if cover:
            parts.append(f'<img src="{escape_html(cover)}" alt="Cover image">')

        i = 0
        while i < len(blocks):
            if blocks[i].get("type") == "unordered-list-item":
                items = []
                while i < len(blocks) and blocks[i].get("type") == "unordered-list-item":
                    items.append(f"<li>{self._render_inline_content(blocks[i], entity_map)}</li>")
                    i += 1
                parts.append(f"<ul>{''.join(items)}</ul>")
                continue
            html = self._render_block(blocks[i], entity_map, media_entities)
            if html:
                parts.append(html)
            i += 1
        return f'<article class="x-article">{chr(10).join(parts)}</article>'

    def _render_block(self, block: Any, entity_map: list[Any], media_entities: list[Any]) -> str:
        block_type = block.get("type")
        if block_type == "header-two":
            return f"<h2>{self._render_inline_content(block, entity_map)}</h2>"
        if block_type == "header-three":
            return f"<h3>{self._render_inline_content(block, entity_map)}</h3>"
        if block_type == "atomic":
            return self._render_atomic_block(block, entity_map, media_entities)
        if not trim(block["text"]):
            return ""
        return f"<p>{self._render_inline_content(block, entity_map)}</p>"

    def _render_atomic_block(self, block: Any, entity_map: list[Any], media_entities: list[Any]) -> str:
        if not block["entityRanges"]:
            return ""
        entity = _entity(entity_map, block["entityRanges"][0]["key"])
        if entity is None:
            return ""

        if entity["type"] == "MEDIA":
            return self._render_media(entity["data"], media_entities)
        if entity["type"] == "MARKDOWN":
            markdown = entity["data"].get("markdown") or ""
            # Strip the wrapping ``` fences.
            match = _CODE_FENCE.match(markdown)
            if match:
                language, code = match[1], match[2]
                attribute = ""
                if language:
                    attribute = f' class="language-{escape_html(language)}" data-lang="{escape_html(language)}"'
                return f"<pre><code{attribute}>{escape_html(code)}</code></pre>"
            return f"<pre><code>{escape_html(markdown)}</code></pre>"
        return ""

    def _render_media(self, data: Any, media_entities: list[Any]) -> str:
        caption = data.get("caption")
        alt = escape_html(caption) if caption else ""
        images = []
        for item in data.get("mediaItems") or []:
            entity = next((e for e in media_entities if str(e["media_id"]) == str(item["mediaId"])), None)
            if entity is None:
                continue
            info = entity["media_info"]
            preview = _member(info.get("preview_image"), "original_img_url")
            if info.get("__typename") == "ApiImage" and info.get("original_img_url"):
                images.append(f'<img src="{escape_html(info["original_img_url"])}" alt="{alt}">')
            elif info.get("__typename") == "ApiVideo" and preview:
                variants = [
                    v
                    for v in (info.get("variants") or [])
                    if v.get("content_type") == "video/mp4" and v.get("bit_rate")
                ]
                variants.sort(key=lambda variant: -(variant.get("bit_rate") or 0))
                video_url = variants[0].get("url") if variants else None
                if video_url:
                    images.append(
                        f'<video src="{escape_html(video_url)}" poster="{escape_html(preview)}" controls></video>'
                    )
                else:
                    images.append(f'<img src="{escape_html(preview)}" alt="{alt}">')

        if images and caption:
            return f"<figure>{chr(10).join(images)}<figcaption>{escape_html(caption)}</figcaption></figure>"
        if images:
            return "\n".join(f"<figure>{image}</figure>" for image in images)
        if caption:
            return f"<figure><figcaption>{escape_html(caption)}</figcaption></figure>"
        return ""

    def _render_inline_content(self, block: Any, entity_map: list[Any]) -> str:
        if not block["text"]:
            return ""
        text = utf16(block["text"])
        markers: list[_Marker] = []

        for style_range in block["inlineStyleRanges"]:
            if style_range.get("style") == "Bold":
                offset, length = style_range["offset"], style_range["length"]
                markers += [_Marker(offset, False, "<strong>"), _Marker(offset + length, True, "</strong>")]

        for entity_range in block["entityRanges"]:
            entity = _entity(entity_map, entity_range["key"])
            if _member(entity, "type") == "LINK" and entity["data"].get("url"):
                offset, length = entity_range["offset"], entity_range["length"]
                tag = f'<a href="{escape_html(entity["data"]["url"])}">'
                markers += [_Marker(offset, False, tag), _Marker(offset + length, True, "</a>")]

        for mention in _member(block.get("data"), "mentions") or []:
            tag = f'<a href="https://x.com/{escape_html(mention["text"])}">'
            markers += [_Marker(mention["fromIndex"], False, tag), _Marker(mention["toIndex"], True, "</a>")]

        for link in _member(block.get("data"), "urls") or []:
            tag = f'<a href="{escape_html(link["text"])}">'
            markers += [_Marker(link["fromIndex"], False, tag), _Marker(link["toIndex"], True, "</a>")]

        return from_utf16(self._apply_markers(text, markers))


def _entity(entity_map: list[Any], key: Any) -> Any:
    entry = next((e for e in entity_map if e.get("key") == str(key)), None)
    return entry["value"] if entry is not None else None
