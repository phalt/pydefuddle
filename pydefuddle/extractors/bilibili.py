"""Port of upstream ``src/extractors/bilibili.ts``."""

import math
from dataclasses import dataclass
from typing import Any

from pydefuddle._date import from_timestamp, to_iso_string
from pydefuddle._js import (
    WHITESPACE,
    encode_uri_component,
    is_number,
    js_get,
    js_or,
    js_re,
    js_string,
    parse_int,
    slice_utf16,
    trim,
    truthy,
)
from pydefuddle._url import URL, InvalidURL, parse_url
from pydefuddle.dom import Document
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.extractors._transcript import Transcript, TranscriptSegment, build_transcript
from pydefuddle.utils.dom import escape_html

FETCH_TIMEOUT = 4.0
TRANSCRIPT_GROUP_GAP_SECONDS = 20
TRANSCRIPT_MAX_GROUP_SECONDS = 30
# Number.MAX_SAFE_INTEGER, the sort key of a track that names no id.
_NO_ID = 2**53 - 1

_HAN_CHAR = js_re(r"/[\u4E00-\u9FFF]/")
_BVID = js_re(r"/\/video\/(BV[0-9A-Za-z]+)\/?/")
_SPACES = js_re(r"/\s+/g")
_NEWLINE = js_re(r"/\n/g")


@dataclass
class _Track:
    lan: str
    lan_doc: str
    subtitle_url: str
    id: Any
    is_ai_subtitle: Any


@dataclass
class _Transcript:
    html: str
    text: str
    language_code: str


class BilibiliExtractor(BaseExtractor):
    # One cache for every instance, as upstream's static Map is.
    _transcript_cache: dict[str, _Transcript] = {}

    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self._bvid: str | None = None

    def can_extract(self) -> bool:
        return bool(self._get_bvid())

    def can_extract_async(self) -> bool:
        return self.can_extract()

    def prefers_async(self) -> bool:
        return True

    def extract(self) -> ExtractorResult:
        return self._build_result()

    async def extract_async(self) -> ExtractorResult:
        bvid = self._get_bvid()
        if not bvid:
            return self._build_result()

        view = await self._fetch_view_data(bvid)
        if not view:
            return self._build_result()

        aid = js_get(view, "aid")
        pages = js_get(view, "pages")
        pages = pages if isinstance(pages, list) else []
        page_number = self._get_page_number()
        page = None
        if pages:
            page = pages[page_number - 1] if page_number <= len(pages) else None
            page = page if page is not None else pages[0]
        cid = js_get(page, "cid")
        usable = truthy(aid) and truthy(cid)
        key = f"{bvid}:{cid}:{self._normalize_language_code(self.options.language)}" if usable else ""

        transcript = None
        if usable:
            if key and key in self._transcript_cache:
                transcript = self._transcript_cache[key]
            else:
                transcript = await self._fetch_transcript(aid, cid, bvid)
                # Only successes are cached: the player API often answers with no subtitle track.
                if key and transcript:
                    self._transcript_cache[key] = transcript
                    if len(self._transcript_cache) > 300:
                        del self._transcript_cache[next(iter(self._transcript_cache))]

        return self._build_result(transcript, view, page, page_number)

    def _get_bvid(self) -> str:
        if self._bvid is None:
            try:
                match = _BVID.match(parse_url(self.url).pathname)
                self._bvid = match[1] if match else ""
            except InvalidURL:
                self._bvid = ""
        return self._bvid

    def _get_page_number(self) -> int:
        try:
            page = parse_int(parse_url(self.url).search_param("p") or "1")
        except InvalidURL:
            return 1
        return page if page is not None and page > 0 else 1

    def _format_description(self, desc: str) -> str:
        safe = _NEWLINE.replace(escape_html(desc), "<br>")
        return f"<p>{safe}</p>" if safe else ""

    def _build_embed_html(self, bvid: str, page_number: int) -> str:
        src = (
            f"https://player.bilibili.com/player.html?bvid={encode_uri_component(bvid)}"
            f"&page={page_number}&high_quality=1&danmaku=0"
        )
        return (
            f'<iframe width="560" height="315" src="{src}" title="Bilibili video player" '
            'frameborder="0" allowfullscreen></iframe>'
        )

    def _build_result(
        self,
        transcript: _Transcript | None = None,
        view: dict[str, Any] | None = None,
        page: Any = None,
        page_number: int | None = None,
    ) -> ExtractorResult:
        bvid = self._get_bvid()
        desc = js_or(js_get(view, "desc"), "")
        pubdate = js_get(view, "pubdate")

        content_html = ""
        if bvid:
            content_html += self._build_embed_html(bvid, page_number or self._get_page_number())
        if truthy(desc):
            content_html += self._format_description(desc)
        if transcript and transcript.html:
            content_html += transcript.html

        variables = {
            "title": js_or(js_get(view, "title"), self.document.title, ""),
            "author": js_or(js_get(view, "owner", "name"), ""),
            "site": "Bilibili",
            "image": js_or(js_get(view, "pic"), ""),
            "published": to_iso_string(from_timestamp(pubdate)) if truthy(pubdate) else "",
            "description": trim(slice_utf16(desc, 200)),
        }
        if truthy(js_get(page, "part")):
            variables["part"] = page["part"]
        if transcript and transcript.text:
            variables["transcript"] = transcript.text
        if transcript and transcript.language_code:
            variables["language"] = transcript.language_code

        return ExtractorResult(content_html=content_html, variables=variables)

    def _normalize_language_code(self, code: Any) -> str:
        return trim(js_or(code, "")).replace("_", "-").lower()

    def _pick_subtitle_track(self, tracks: list[_Track], preferred_lang: str | None = None) -> _Track | None:
        """The best track: the caller's language first, then a human one, then Chinese and English."""
        if not tracks:
            return None

        pref = self._normalize_language_code(preferred_lang)
        pref_base = pref.split("-")[0] if pref else ""

        def rank(track: _Track) -> tuple[int, int, int, float, str, str]:
            code = self._normalize_language_code(track.lan)
            pref_score = 3
            if pref:
                if code == pref:
                    pref_score = 0
                elif pref_base and code == pref_base:
                    pref_score = 1
                elif pref_base and code.split("-")[0] == pref_base:
                    pref_score = 2
            doc = trim(track.lan_doc).lower()
            ai = 1 if track.is_ai_subtitle or "ai" in doc or "auto" in doc or "自动" in doc else 0
            return (
                pref_score,
                ai,
                _lang_priority(code),
                track.id if is_number(track.id) else _NO_ID,
                doc,
                _stable_url_key(track.subtitle_url),
            )

        return min(tracks, key=rank)

    async def _fetch_view_data(self, bvid: str) -> dict[str, Any] | None:
        try:
            url = f"https://api.bilibili.com/x/web-interface/view?bvid={encode_uri_component(bvid)}"
            response = await self.fetch(url, headers={"Accept": "application/json"}, timeout=FETCH_TIMEOUT)
            if not response.ok:
                return None
            json = response.json()
            if js_get(json, "code") != 0:
                return None
            return json.get("data")
        except Exception:
            return None

    def _parse_subtitle_tracks(self, json: Any) -> list[_Track]:
        for name in ("subtitles", "list", "tracks"):
            candidate = js_get(json, "data", "subtitle", name)
            if not isinstance(candidate, list):
                continue
            tracks = [
                _Track(
                    lan=js_string(_coalesce(track, "lan", "lang", "language")),
                    lan_doc=js_string(js_get(track, "lan_doc")) if truthy(js_get(track, "lan_doc")) else "",
                    subtitle_url=js_string(_coalesce(track, "subtitle_url", "subtitleUrl", "url")),
                    id=_first_number(track, "id", "subtitle_id"),
                    is_ai_subtitle=_ai_flag(track),
                )
                for track in candidate
            ]
            return [track for track in tracks if track.lan and track.subtitle_url]
        return []

    async def _fetch_player_v2(self, url: str) -> list[_Track]:
        response = await self.fetch(url, headers={"Accept": "application/json"}, timeout=FETCH_TIMEOUT)
        if not response.ok:
            return []
        json = response.json()
        code = js_get(json, "code")
        if not is_number(code) or code != 0:
            return []
        return self._parse_subtitle_tracks(json)

    async def _fetch_transcript(self, aid: Any, cid: Any, bvid: str) -> _Transcript | None:
        try:
            query = f"&cid={encode_uri_component(js_string(cid))}"
            # A fixed order keeps repeated extraction of one page stable: wbi/v2 is the
            # most complete, then v2 with the bvid, then v2 with the aid.
            urls = [
                f"https://api.bilibili.com/x/player/wbi/v2?bvid={encode_uri_component(js_string(bvid))}"
                f"&aid={encode_uri_component(js_string(aid))}{query}",
                f"https://api.bilibili.com/x/player/v2?bvid={encode_uri_component(js_string(bvid))}{query}",
                f"https://api.bilibili.com/x/player/v2?aid={encode_uri_component(js_string(aid))}{query}",
            ]
            tracks = await self._fetch_player_v2(urls[0])
            if not tracks:
                tracks = await self._fetch_player_v2(urls[1])
                if not tracks:
                    tracks = await self._fetch_player_v2(urls[2])
            if not tracks:
                return None

            picked = self._pick_subtitle_track(tracks, self.options.language)
            if not picked or not picked.subtitle_url:
                return None

            subtitle_url = self._normalize_subtitle_url(picked.subtitle_url)
            if not subtitle_url or not self._is_allowed_subtitle_host(subtitle_url):
                return None

            # No User-Agent header here. Browsers forbid it, and Firefox extensions send it
            # anyway, which starts a CORS preflight that the subtitle CDN refuses with 405.
            response = await self.fetch(
                subtitle_url.href, headers={"Accept": "application/json"}, timeout=FETCH_TIMEOUT
            )
            if not response.ok:
                return None
            transcript = self._parse_subtitle_json(response.json())
            if not transcript:
                return None
            return _Transcript(transcript.html, transcript.text, picked.lan)
        except Exception:
            return None

    def _normalize_subtitle_url(self, url: str) -> URL | None:
        try:
            text = trim(url or "")
            if not text:
                return None
            # bilibili often answers with a protocol-relative URL: //i0.hdslb.com/...
            parsed = parse_url(f"https:{text}" if text.startswith("//") else text)
            return parsed if parsed.scheme == "https" else None
        except InvalidURL:
            return None

    def _is_allowed_subtitle_host(self, url: URL) -> bool:
        return (url.hostname or "").lower().endswith((".hdslb.com", ".bilibili.com"))

    def _parse_subtitle_json(self, json: Any) -> Transcript | None:
        body = js_get(json, "body")
        lines = []
        for line in body if isinstance(body, list) else []:
            start = line["from"] if is_number(js_get(line, "from")) else math.nan
            end = line["to"] if is_number(js_get(line, "to")) else start
            lines.append((start, end, trim(js_or(js_get(line, "content"), ""))))
        cleaned = sorted((line for line in lines if math.isfinite(line[0]) and line[2]), key=lambda line: line[0])
        if not cleaned:
            return None
        return build_transcript("bilibili", self._group_subtitle_lines(cleaned))

    def _group_subtitle_lines(self, lines: list[tuple[float, float, str]]) -> list[TranscriptSegment]:
        groups: list[TranscriptSegment] = []
        start, end, text = lines[0]

        def flush() -> None:
            normalized = trim(_SPACES.replace(text, " "))
            if normalized:
                segment = TranscriptSegment(max(0, math.floor(start)), normalized, speaker_change=len(groups) > 0)
                groups.append(segment)

        for line_start, line_end, line_text in lines[1:]:
            if line_start - end > TRANSCRIPT_GROUP_GAP_SECONDS or (
                max(line_end, line_start) - start > TRANSCRIPT_MAX_GROUP_SECONDS
            ):
                flush()
                start, end, text = line_start, line_end, line_text
                continue
            text = self._concat_transcript_text(text, line_text)
            end = max(end, line_end)

        flush()
        return groups

    def _concat_transcript_text(self, prev: str, next: str) -> str:
        a = prev.rstrip(WHITESPACE)
        b = next.lstrip(WHITESPACE)
        if not a:
            return b
        if not b:
            return a
        if _HAN_CHAR.test(a[-1]) and _HAN_CHAR.test(b[0]):
            return a + b
        return f"{a} {b}"


def _coalesce(item: Any, *names: str) -> Any:
    """``item?.a ?? item?.b ?? ''``."""
    return next((value for name in names if (value := js_get(item, name)) is not None), "")


def _first_number(item: Any, *names: str) -> Any:
    return next((value for name in names if is_number(value := js_get(item, name))), None)


def _ai_flag(track: Any) -> Any:
    flag = js_get(track, "is_ai_subtitle")
    if isinstance(flag, bool):
        return flag
    ai_type = js_get(track, "ai_type")
    return ai_type > 0 if is_number(ai_type) else None


def _lang_priority(code: str) -> int:
    """A stable language order for when the caller names none."""
    if code in ("zh-cn", "zh-hans"):
        return 0
    if code == "zh":
        return 1
    if code.startswith("zh-"):
        return 2
    if code == "en" or code.startswith("en-"):
        return 3
    return 4


def _stable_url_key(url: str) -> str:
    text = trim(url or "")
    if not text:
        return ""
    try:
        parsed = parse_url(f"https:{text}" if text.startswith("//") else text)
        return f"{(parsed.hostname or '').lower()}{parsed.pathname}"
    except InvalidURL:
        return text.split("?")[0].split("#")[0]
