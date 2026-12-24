"""Port of upstream ``src/extractors/youtube.ts``."""

import asyncio
import json as json_lib
import logging
import math
from dataclasses import dataclass, replace
from typing import Any

from pydefuddle._js import (
    WHITESPACE,
    is_number,
    js_get,
    js_or,
    js_re,
    parse_float,
    parse_int,
    slice_utf16,
    trim,
    truthy,
)
from pydefuddle._url import parse_url
from pydefuddle.dom import Document, Element
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.extractors._transcript import TranscriptChapter, TranscriptSegment, build_transcript
from pydefuddle.utils import CJK_CHAR_RANGES, count_words
from pydefuddle.utils.dom import escape_html

logger = logging.getLogger("pydefuddle")

_CJK_SENTENCE_PUNCT = "\u3002\uff01\uff1f"  # 。！？
_CJK_CLOSE_QUOTES = "\u300d\u300f\uff09"  # 」』）
_CLOSERS = "\"'\u2019\u201d)" + _CJK_CLOSE_QUOTES
_SENTENCE_END = js_re(f"/[.!?{_CJK_SENTENCE_PUNCT}][{_CLOSERS}]*\\s*$/")
_QUESTION_END = js_re(f"/[?\uff1f][{_CLOSERS}]*\\s*$/")
_SPEAKER_MARKER = js_re(r"/^(>>|-\s)/")
_SPEAKER_STRIP = js_re(r"/^(>>\s*|-\s+)/")
_TRAILING_COMMA = js_re(r"/,\s*$/")
TRANSCRIPT_GROUP_GAP_SECONDS = 20
TRANSCRIPT_MAX_GROUP_SECONDS = 30
# Latin: sentence punctuation, optional quotes, whitespace, an uppercase letter.
# CJK: fullwidth sentence punctuation, optional close quotes, any CJK character.
_MID_TEXT_SENTENCE_BOUNDARY = js_re(
    "/^(.*[.!?][\"'\u2019\u201d)]*)\\s+([A-Z].*)$"
    f"|^(.*[{_CJK_SENTENCE_PUNCT}][{_CJK_CLOSE_QUOTES}]*)([{CJK_CHAR_RANGES}].*)$/"
)
TURN_MERGE_MAX_WORDS = 80
TURN_MERGE_MAX_SPAN_SECONDS = 45
SHORT_UTTERANCE_MAX_WORDS = 3
FIRST_GROUP_MERGE_MIN_WORDS = 8
_AFFIRMATIVE = js_re(r"/^(mhm|yeah|yes|yep|right|okay|ok|absolutely|sure|exactly|uh-huh|mm-hmm)[.!,]?\s+/i")

FETCH_TIMEOUT = 4.0

# The unofficial InnerTube API. The version may need a change when Google changes the API.
INNERTUBE_API_URL = "https://www.youtube.com/youtubei/v1/player?prettyPrint=false"
INNERTUBE_CLIENT_VERSION = "20.10.38"
INNERTUBE_CONTEXT = {"client": {"clientName": "ANDROID", "clientVersion": INNERTUBE_CLIENT_VERSION}}
INNERTUBE_USER_AGENT = f"com.google.android.youtube/{INNERTUBE_CLIENT_VERSION} (Linux; U; Android 14)"
INNERTUBE_NEXT_URL = "https://www.youtube.com/youtubei/v1/next?prettyPrint=false"
INNERTUBE_IOS_CONTEXT = {"client": {"clientName": "IOS", "clientVersion": "20.10.3"}}
INNERTUBE_WEB_CONTEXT = {"client": {"clientName": "WEB", "clientVersion": "2.20240101.00.00"}}

_DESKTOP_SELECTORS = {
    "segments": "ytd-transcript-segment-renderer",
    "timestamp": ".segment-timestamp",
    "text": ".segment-text",
    "chapters": "",
}
_MOBILE_SELECTORS = {
    "segments": "transcript-segment-view-model",
    "timestamp": ".ytwTranscriptSegmentViewModelTimestamp",
    "text": "span.yt-core-attributed-string",
    "chapters": "timeline-chapter-view-model h3",
}

_LANGUAGE_BUTTON = (
    'ytd-engagement-panel-section-list-renderer[target-id="engagement-panel-searchable-transcript"] '
    "#footer yt-sort-filter-sub-menu-renderer yt-dropdown-menu button"
)
_DESKTOP_CONTAINER = (
    'ytd-engagement-panel-section-list-renderer[target-id="engagement-panel-searchable-transcript"] #segments-container'
)
_MOBILE_CONTAINER = "ytm-macro-markers-list-renderer .ytm-macro-markers-list-container"

_P_SEGMENT = js_re(r"/<p\s+t=\"(\d+)\"[^>]*>([\s\S]*?)<\/p>/g")
_S_TEXT = js_re(r"/<s[^>]*>([^<]*)<\/s>/g")
_TEXT_SEGMENT = js_re(r"/<text\s+start=\"([^\"]*)\"[^>]*>([\s\S]*?)<\/text>/g")
_TAG = js_re(r"/<[^>]+>/g")
_NEWLINE = js_re(r"/\n/g")
_RUN_OF_SPACES = js_re(r"/\s{2,}/g")
_HEX_ENTITY = js_re(r"/&#x([0-9a-fA-F]+);/g")
_DECIMAL_ENTITY = js_re(r"/&#(\d+);/g")
_PARENTHESES = js_re(r"/\s*\([^)]*\)\s*/g")
_SPACES = js_re(r"/\s+/g")
_UNDERSCORE = js_re(r"/_/g")
_DECIMAL = js_re(r"/^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/")


@dataclass
class _Segment:
    start: float
    text: str


@dataclass
class _Turn:
    start: float
    segments: list[_Segment]
    speaker_change: bool
    speaker: int | None = None


@dataclass
class _Transcript:
    html: str
    text: str
    language_code: str | None = None


def _js_number(text: str) -> float:
    """``Number(text)`` for a decimal number, and NaN for anything else a timestamp can hold."""
    stripped = trim(text)
    if not stripped:
        return 0.0
    return float(stripped) if _DECIMAL.test(stripped) else math.nan


def _is_index_of(value: Any, items: list[Any]) -> bool:
    return is_number(value) and float(value).is_integer() and 0 <= value < len(items)


def _is_asr(track: Any) -> bool:
    return js_get(track, "kind") == "asr"


def _dumps(body: dict[str, Any]) -> str:
    """``JSON.stringify(body)``."""
    return json_lib.dumps(body, separators=(",", ":"), ensure_ascii=False)


class YoutubeExtractor(BaseExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self._inline_json: dict[str, Any] = {}
        self._video_id: str | None = None

    def can_extract(self) -> bool:
        return True

    def can_extract_async(self) -> bool:
        return True

    def prefers_async(self) -> bool:
        return True

    def extract(self) -> ExtractorResult:
        return self._build_result(self._extract_transcript_from_existing_dom())

    async def extract_async(self) -> ExtractorResult:
        existing = self._extract_transcript_from_existing_dom()
        if self._should_use_existing_dom_transcript(existing):
            return self._build_result(existing)

        # Upstream's last resort opens YouTube's own transcript panel and reads the segments it
        # renders. That needs a browser window, which a parsed page has not.
        return self._build_result(await self._fetch_transcript() or existing)

    def _normalize_language_code(self, code: Any) -> str:
        return _UNDERSCORE.replace(trim(js_or(code, "")), "-").lower()

    def _language_code_matches_preference(self, language_code: Any, preferred: str | None) -> bool:
        """True when the code satisfies the preference: the same code, or one side is the bare base.

        A regional variant does not satisfy another one: zh-Hant does not satisfy zh-CN. The API
        path is more permissive, see ``_find_preferred_caption_track``.
        """
        a = self._normalize_language_code(language_code)
        b = self._normalize_language_code(preferred)
        if not a or not b:
            return False
        if a == b:
            return True
        a_base, b_base = a.split("-")[0], b.split("-")[0]
        return a_base == b_base and (a == a_base or b == b_base)

    def _should_use_existing_dom_transcript(self, transcript: _Transcript | None) -> bool:
        if not transcript:
            return False
        if not self.options.language:
            return True
        return self._language_code_matches_preference(transcript.language_code, self.options.language)

    def _get_caption_tracks(self, player_data: Any) -> list[Any]:
        tracks = js_get(player_data, "captions", "playerCaptionsTracklistRenderer", "captionTracks")
        return tracks if isinstance(tracks, list) else []

    def _find_preferred_caption_track(self, caption_tracks: list[Any], preferred: Any) -> Any:
        """The best track for the language. Also matches across regional variants as a last resort."""
        norm = self._normalize_language_code(preferred)
        if not norm:
            return None
        base = norm.split("-")[0]
        codes = [(track, self._normalize_language_code(js_get(track, "languageCode"))) for track in caption_tracks]

        def find_best(accept: Any) -> Any:
            # At each level of precision, a track that is not auto-generated comes first.
            matches = [item for item in codes if accept(item[1])]
            return next((track for track, _ in matches if not _is_asr(track)), matches[0][0] if matches else None)

        return (
            find_best(lambda code: code == norm)
            or find_best(lambda code: code == base)
            or find_best(lambda code: code.split("-")[0] == base)
        )

    def _language_base(self, code: Any) -> str:
        return self._normalize_language_code(code).split("-")[0]

    def _is_english_track(self, track: Any) -> bool:
        return self._language_base(js_get(track, "languageCode")) == "en"

    def _get_audio_tracks(self, player_data: Any) -> list[Any]:
        tracks = js_get(player_data, "captions", "playerCaptionsTracklistRenderer", "audioTracks")
        return tracks if isinstance(tracks, list) else []

    def _get_default_audio_track(self, player_data: Any) -> Any:
        """The audio track YouTube marks as default.

        The order of several audio tracks varies between requests, so without a valid index
        none is assumed.
        """
        audio_tracks = self._get_audio_tracks(player_data)
        index = js_get(player_data, "captions", "playerCaptionsTracklistRenderer", "defaultAudioTrackIndex")
        if _is_index_of(index, audio_tracks):
            return audio_tracks[int(index)]
        return audio_tracks[0] if len(audio_tracks) == 1 else None

    def _get_default_caption_track(self, caption_tracks: list[Any], player_data: Any) -> Any:
        """YouTube's default caption for the current audio track.

        Translation tracks are listed alphabetically, so index 0 is usually a translation
        rather than the spoken language.
        """
        renderer = js_get(player_data, "captions", "playerCaptionsTracklistRenderer")
        if not renderer or not caption_tracks:
            return None

        # An explicit default caption still comes from the first audio track when none is default.
        audio_track = self._get_default_audio_track(player_data)
        explicit = audio_track if audio_track is not None else (self._get_audio_tracks(player_data) or [None])[0]
        candidates = [js_get(explicit, "defaultCaptionTrackIndex"), js_get(renderer, "defaultCaptionTrackIndex")]
        index = next((value for value in candidates if _is_index_of(value, caption_tracks)), None)
        if index is not None:
            return caption_tracks[int(index)]

        # An auto-dubbed video can carry several ASR tracks but no default caption index. Match
        # the default audio's language, such as "ja.4" or "en-US.10", and prefer a manual track.
        audio_track_id = js_get(audio_track, "audioTrackId")
        audio_language = audio_track_id.split(".")[0] if isinstance(audio_track_id, str) else None
        manual = [track for track in caption_tracks if not _is_asr(track)]
        return self._find_preferred_caption_track(manual, audio_language) or self._find_preferred_caption_track(
            caption_tracks, audio_language
        )

    def _get_original_language_track(self, caption_tracks: list[Any], player_data: Any) -> Any:
        """Without a default audio language, read the spoken language off the ASR track."""
        # A dub adds its own ASR track, which can be listed first. The default audio's
        # captionTrackIndices only order the ASR tracks, and their first entry is often a
        # translation, so it is not taken as it stands.
        indices = js_get(self._get_default_audio_track(player_data), "captionTrackIndices")
        associated = [
            caption_tracks[int(index)]
            for index in (indices if isinstance(indices, list) else [])
            if _is_index_of(index, caption_tracks)
        ]
        asr = next((track for track in associated if _is_asr(track)), None)
        if asr is None:
            asr = next((track for track in caption_tracks if _is_asr(track)), None)
        base = self._language_base(js_get(asr, "languageCode"))
        if not base:
            return None

        manual = next(
            (
                track
                for track in caption_tracks
                if not _is_asr(track) and self._language_base(js_get(track, "languageCode")) == base
            ),
            None,
        )
        return manual if manual is not None else asr

    def _pick_caption_track(self, caption_tracks: list[Any], player_data: Any = None) -> Any:
        if not caption_tracks:
            return None

        if self.options.language:
            match = self._find_preferred_caption_track(caption_tracks, self.options.language)
            if match:
                return match

        default_track = self._get_default_caption_track(caption_tracks, player_data)
        if default_track:
            return default_track

        original = self._get_original_language_track(caption_tracks, player_data)
        if original:
            return original

        # English including its regional variants, before the first translation track.
        manual = [track for track in caption_tracks if not _is_asr(track)]
        pool = manual or caption_tracks
        return next((track for track in pool if self._is_english_track(track)), None) or pool[0]

    def _get_track_display_name(self, track: Any) -> str:
        runs = js_get(track, "name", "runs")
        from_runs = trim("".join(js_or(js_get(run, "text"), "") for run in runs)) if isinstance(runs, list) else ""
        return js_or(js_get(track, "name", "simpleText"), from_runs, "")

    def _normalize_language_label(self, label: str) -> str:
        return trim(_SPACES.replace(_PARENTHESES.replace(label, " "), " ")).lower()

    def _get_transcript_language_code_from_dom(self) -> str | None:
        button = self.document.query_selector(_LANGUAGE_BUTTON)
        selected = trim(button.text_content) if button else ""
        caption_tracks = self._get_caption_tracks(self._get_validated_player_response())
        only = caption_tracks[0] if len(caption_tracks) == 1 else None

        if not selected:
            return js_get(only, "languageCode")

        label = self._normalize_language_label(selected)
        match = next(
            (
                track
                for track in caption_tracks
                if self._normalize_language_label(self._get_track_display_name(track)) == label
            ),
            None,
        )
        return js_or(js_get(match, "languageCode"), js_get(only, "languageCode"))

    def _get_inline_chapters(self) -> list[TranscriptChapter]:
        video_id = self._get_video_id()
        data = self._parse_inline_json("ytInitialData")
        if not data:
            return []

        # After YouTube navigates in the page, ytInitialData is stale from the previous load.
        if video_id:
            current = js_get(data, "currentVideoEndpoint", "watchEndpoint", "videoId")
            endpoint = js_get(data, "endpoint", "watchEndpoint", "videoId")
            if current != video_id and endpoint != video_id:
                return []

        return self._extract_chapters_from_player_bar(data) or self._extract_chapters_from_engagement_panels(data)

    def _get_transcript_container(self) -> Element | None:
        return self.document.query_selector(_DESKTOP_CONTAINER) or self.document.query_selector(_MOBILE_CONTAINER)

    def _get_transcript_selectors(self, container: Element) -> dict[str, str] | None:
        if container.query_selector_all(_DESKTOP_SELECTORS["segments"]):
            return _DESKTOP_SELECTORS
        if container.query_selector_all(_MOBILE_SELECTORS["segments"]):
            return _MOBILE_SELECTORS
        return None

    def _build_transcript_from_container(
        self, container: Element, chapters: list[TranscriptChapter]
    ) -> _Transcript | None:
        if not container.children:
            return None

        selectors = self._get_transcript_selectors(container)
        if not selectors:
            return None

        dom_chapters: list[TranscriptChapter] = []
        if selectors["chapters"]:
            for chapter in container.query_selector_all(selectors["chapters"]):
                title = trim(chapter.text_content)
                if not title:
                    continue
                # The timestamp sits in the panel item after the one holding the chapter title.
                item = chapter.closest("macro-markers-panel-item-view-model")
                sibling = item.next_element_sibling if item else None
                stamp = sibling.query_selector(selectors["timestamp"]) if sibling else None
                seconds = self._parse_timestamp(trim(stamp.text_content) if stamp else "")
                if seconds is not None:
                    dom_chapters.append(TranscriptChapter(title, seconds))

        segments: list[_Segment] = []
        for element in container.query_selector_all(selectors["segments"]):
            stamp = element.query_selector(selectors["timestamp"])
            text_el = element.query_selector(selectors["text"])
            if not stamp or not text_el:
                continue
            text = trim(text_el.text_content)
            if not text:
                continue
            seconds = self._parse_timestamp(trim(stamp.text_content))
            if seconds is not None:
                segments.append(_Segment(seconds, text))

        if not segments:
            return None

        transcript = build_transcript("youtube", self._group_transcript_segments(segments), chapters or dom_chapters)
        return _Transcript(transcript.html, transcript.text, self._get_transcript_language_code_from_dom())

    def _extract_transcript_from_existing_dom(self) -> _Transcript | None:
        try:
            container = self._get_transcript_container()
            if not container:
                return None
            return self._build_transcript_from_container(container, self._get_inline_chapters())
        except Exception:
            logger.warning("YoutubeExtractor: failed to extract transcript from existing DOM", exc_info=True)
            return None

    def _build_result(self, transcript: _Transcript | None = None) -> ExtractorResult:
        video_data = self._get_video_data()
        description = js_or(js_get(video_data, "description"), "")
        thumbnail = js_get(video_data, "thumbnailUrl")
        content_html = (
            f'<iframe width="560" height="315" src="https://www.youtube.com/embed/{self._get_video_id()}"'
            ' title="YouTube video player" frameborder="0" allow="accelerometer; autoplay; clipboard-write;'
            ' encrypted-media; gyroscope; picture-in-picture; web-share"'
            ' referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>'
            f"{self._format_description(description)}"
        )

        if transcript and transcript.html:
            content_html += transcript.html

        variables = {
            "title": js_or(js_get(video_data, "name"), ""),
            "author": self._get_channel_name(video_data),
            "site": "YouTube",
            "image": (js_or(thumbnail[0], "") if thumbnail else "") if isinstance(thumbnail, list) else "",
            "published": js_or(js_get(video_data, "uploadDate"), ""),
            "description": trim(slice_utf16(description, 200)),
        }
        if transcript and transcript.text:
            variables["transcript"] = transcript.text
        if transcript and transcript.language_code:
            variables["language"] = transcript.language_code

        return ExtractorResult(content_html=content_html, variables=variables)

    def _format_description(self, description: str) -> str:
        return f"<p>{_NEWLINE.replace(escape_html(description), '<br>')}</p>"

    def _get_video_data(self) -> dict[str, Any]:
        """The video metadata, from ld+json where it names the current video, else the og tags."""
        video_id = self._get_video_id()
        fallback: Any = None

        # ld+json is read from the page, not from schema_org_data, so that it can be checked
        # against the current video: YouTube drops the VideoObject block when it navigates.
        for script in self.document.query_selector_all('script[type="application/ld+json"]'):
            try:
                data = json_lib.loads(script.text_content)
                items = data if isinstance(data, list) else [data]
                video_object = next((item for item in items if self._is_this_video(item, video_id)), None)
                # A VideoObject with a "description" is the main metadata block, and holds
                # "@id", "name", "author", "duration", "embedUrl", "uploadDate" and more.
                if video_object and truthy(js_get(video_object, "description")):
                    return video_object
                # A VideoObject with a "comment" describes the first comment on the page. It
                # still names the video, so keep it in case nothing better comes along.
                if video_object and (truthy(js_get(video_object, "comment")) or not fallback):
                    fallback = video_object
            except Exception:
                continue

        if fallback:
            return fallback

        # YouTube usually leaves the og tags alone when it navigates, so check them too.
        if video_id:
            if video_id in self._meta_content('meta[property="og:url"]'):
                return {
                    "name": self._meta_content('meta[property="og:title"]'),
                    "description": self._meta_content('meta[property="og:description"]'),
                    "thumbnailUrl": self._meta_content('meta[property="og:image"]'),
                }

        return {}

    def _is_this_video(self, item: Any, video_id: str) -> bool:
        if js_get(item, "@type") != "VideoObject":
            return False
        if not video_id:
            return True
        return video_id in js_or(js_get(item, "@id"), js_get(item, "url"), js_get(item, "embedUrl"), "")

    def _meta_content(self, selector: str) -> str:
        element = self.document.query_selector(selector)
        return (element.get_attribute("content") or "") if element else ""

    def _get_channel_name(self, video_data: dict[str, Any]) -> str:
        return js_or(
            self._get_channel_name_from_dom(),
            self._get_channel_name_from_player_response(),
            js_get(video_data, "author"),
            "",
        )

    def _get_channel_name_from_dom(self) -> str:
        for selector in ('ytd-video-owner-renderer #channel-name a[href^="/@"]', '#owner-name a[href^="/@"]'):
            element = self.document.query_selector(selector)
            if element and trim(element.text_content):
                return trim(element.text_content)
        return self._get_channel_name_from_microdata()

    def _get_channel_name_from_microdata(self) -> str:
        root = self.document.query_selector('[itemprop="author"]')
        if not root:
            return ""

        for selector in ('meta[itemprop="name"]', 'link[itemprop="name"]'):
            element = root.query_selector(selector)
            if element and element.get_attribute("content"):
                return trim(element.get_attribute("content") or "")

        text = root.query_selector('[itemprop="name"], a, span')
        return trim(text.text_content) if text else ""

    def _get_channel_name_from_player_response(self) -> str:
        data = self._get_validated_player_response()
        if not data:
            return ""
        return js_or(
            js_get(data, "videoDetails", "author"),
            js_get(data, "videoDetails", "ownerChannelName"),
            js_get(data, "microformat", "playerMicroformatRenderer", "ownerChannelName"),
            "",
        )

    def _get_validated_player_response(self, video_id: str | None = None) -> Any:
        """``ytInitialPlayerResponse``, but only when it names the expected video."""
        video_id = self._get_video_id() if video_id is None else video_id
        if not video_id:
            return None
        data = self._parse_inline_json("ytInitialPlayerResponse")
        if not data:
            return None
        detail = js_get(data, "videoDetails", "videoId")
        microformat = js_get(data, "microformat", "playerMicroformatRenderer", "externalVideoId")
        return data if detail == video_id or microformat == video_id else None

    def _parse_inline_json(self, global_name: str) -> Any:
        if global_name in self._inline_json:
            return self._inline_json[global_name]

        for script in self.document.query_selector_all("script"):
            text = script.text_content
            if global_name not in text:
                continue

            start = text.find("{", text.find(global_name))
            if start == -1:
                continue

            # A brace inside a string, such as one in a video title, does not count.
            depth = 0
            scan = "code"
            for index in range(start, len(text)):
                char = text[index]
                if scan == "escape":
                    scan = "string"
                elif scan == "string":
                    if char == "\\":
                        scan = "escape"
                    elif char == '"':
                        scan = "code"
                elif char == '"':
                    scan = "string"
                elif char == "{":
                    depth += 1
                elif char == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            parsed = json_lib.loads(text[start : index + 1])
                        except ValueError:
                            logger.warning("YoutubeExtractor: failed to parse inline JSON", exc_info=True)
                            break
                        self._inline_json[global_name] = parsed
                        return parsed

        return None

    async def _fetch_transcript(self) -> _Transcript | None:
        try:
            video_id = self._get_video_id()
            if not video_id:
                return None

            chapters = asyncio.ensure_future(self._fetch_chapters(video_id))

            # The caption XML of the inline data needs no API call, so start it at once.
            inline_track = self._get_inline_caption_track()
            inline_xml = (
                asyncio.ensure_future(self._fetch_caption_xml(inline_track, chapters)) if inline_track else None
            )
            # Let both requests go out before the player request, as upstream does.
            await asyncio.sleep(0)

            player_data = await self._fetch_player_data(video_id)
            api_track = (
                self._pick_caption_track(self._get_caption_tracks(player_data), player_data) if player_data else None
            )

            # Fetch the API track's XML, unless the inline path is already fetching that URL.
            api_base_url = js_get(api_track, "baseUrl")
            api_result = None
            if truthy(api_base_url) and api_base_url != js_get(inline_track, "baseUrl"):
                api_result = await self._fetch_caption_xml(api_track, chapters)
            if api_result:
                return api_result

            return await inline_xml if inline_xml else None
        except Exception:
            logger.warning("YoutubeExtractor: failed to fetch transcript", exc_info=True)
            return None

    def _get_inline_caption_track(self) -> Any:
        data = self._get_validated_player_response()
        tracks = self._get_caption_tracks(data)
        if not tracks:
            return None
        track = self._pick_caption_track(tracks, data)
        return track if truthy(js_get(track, "baseUrl")) else None

    async def _fetch_caption_xml(self, track: Any, chapters: "asyncio.Future[list[TranscriptChapter]]") -> Any:
        try:
            # Check the URL, so that a server-side caller cannot be pointed at another host.
            if not (parse_url(track["baseUrl"]).hostname or "").endswith(".youtube.com"):
                return None

            headers = {"User-Agent": "Mozilla/5.0"}
            if self.options.language:
                headers["Accept-Language"] = self.options.language
            response = await self.fetch(track["baseUrl"], headers=headers, timeout=FETCH_TIMEOUT)
            if not response.ok:
                return None

            xml = response.text
            if not xml:
                return None

            return self._parse_transcript_xml(xml, js_or(js_get(track, "languageCode"), "en"), await chapters)
        except Exception:
            return None

    async def _fetch_player_data(self, video_id: str) -> Any:
        # The iOS client needs no special User-Agent, which a browser extension cannot set.
        # Then the Android client, which does and so only works outside an extension page.
        # Then the WEB client, and last the inline data for the requested video.
        for context, user_agent in (
            (INNERTUBE_IOS_CONTEXT, ""),
            (INNERTUBE_CONTEXT, INNERTUBE_USER_AGENT),
            (INNERTUBE_WEB_CONTEXT, ""),
        ):
            try:
                headers = {"Content-Type": "application/json"}
                if user_agent:
                    headers["User-Agent"] = user_agent
                if self.options.language:
                    headers["Accept-Language"] = self.options.language
                response = await self.fetch(
                    INNERTUBE_API_URL,
                    method="POST",
                    headers=headers,
                    body=_dumps({"context": context, "videoId": video_id}),
                    timeout=FETCH_TIMEOUT,
                )
                if response.ok:
                    data = response.json()
                    if self._get_caption_tracks(data):
                        return data
            except Exception:
                continue

        fallback = self._get_validated_player_response(video_id)
        return fallback if self._get_caption_tracks(fallback) else None

    async def _fetch_chapters(self, video_id: str) -> list[TranscriptChapter]:
        inline = self._get_inline_chapters()
        if inline:
            return inline

        try:
            headers = {"Content-Type": "application/json"}
            if self.options.language:
                headers["Accept-Language"] = self.options.language
            response = await self.fetch(
                INNERTUBE_NEXT_URL,
                method="POST",
                headers=headers,
                body=_dumps({"context": INNERTUBE_WEB_CONTEXT, "videoId": video_id}),
                timeout=FETCH_TIMEOUT,
            )
            if not response.ok:
                return []
            data = response.json()

            # The player bar holds the chapters the uploader wrote. Without those, the
            # engagement panels hold the "Key moments" built from description timestamps.
            return self._extract_chapters_from_player_bar(data) or self._extract_chapters_from_engagement_panels(data)
        except Exception:
            return []

    def _extract_chapters_from_player_bar(self, data: Any) -> list[TranscriptChapter]:
        markers = js_get(
            data,
            "playerOverlays",
            "playerOverlayRenderer",
            "decoratedPlayerBarRenderer",
            "decoratedPlayerBarRenderer",
            "playerBar",
            "multiMarkersPlayerBarRenderer",
            "markersMap",
        )
        if not isinstance(markers, list):
            return []

        chapters = []
        for panel in markers:
            chapter_list = js_get(panel, "value", "chapters")
            if not isinstance(chapter_list, list):
                continue
            for marker in chapter_list:
                chapter = js_get(marker, "chapterRenderer")
                if not chapter:
                    continue
                title = js_or(js_get(chapter, "title", "simpleText"), "")
                start = js_get(chapter, "timeRangeStartMillis")
                if truthy(title) and is_number(start):
                    chapters.append(TranscriptChapter(title, start / 1000))
        return chapters

    def _extract_chapters_from_engagement_panels(self, data: Any) -> list[TranscriptChapter]:
        panels = js_get(data, "engagementPanels")
        if not isinstance(panels, list):
            return []

        chapters = []
        for panel in panels:
            items = js_get(
                panel, "engagementPanelSectionListRenderer", "content", "macroMarkersListRenderer", "contents"
            )
            if not isinstance(items, list):
                continue
            for item in items:
                renderer = js_get(item, "macroMarkersListItemRenderer")
                if not renderer:
                    continue
                title = js_or(js_get(renderer, "title", "simpleText"), "")
                time_text = js_or(js_get(renderer, "timeDescription", "simpleText"), "")
                if not truthy(title) or not truthy(time_text):
                    continue
                seconds = self._parse_timestamp(time_text)
                if seconds is not None:
                    chapters.append(TranscriptChapter(title, seconds))
        return chapters

    def _parse_timestamp(self, timestamp: str) -> float | None:
        parts = [_js_number(part) for part in timestamp.split(":")]
        if any(math.isnan(part) for part in parts):
            return None
        if len(parts) == 3:
            return parts[0] * 3600 + parts[1] * 60 + parts[2]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
        return None

    def _parse_transcript_xml(
        self, xml: str, language_code: str, chapters: list[TranscriptChapter] | None = None
    ) -> _Transcript | None:
        segments: list[_Segment] = []

        # The srv3 format: <p t="ms" d="ms"><s>word</s>...</p>
        for match in _P_SEGMENT.finditer(xml):
            inner = match[2]
            text = "".join(word[1] for word in _S_TEXT.finditer(inner))
            # Without <s> children, strip every tag instead.
            if not text:
                text = _TAG.replace(inner, "")
            # Subtitle line breaks become spaces.
            text = _RUN_OF_SPACES.replace(_NEWLINE.replace(text, " "), " ")
            text = self._decode_entities(text)
            if trim(text):
                segments.append(_Segment((parse_int(match[1]) or 0) / 1000, trim(text)))

        # The simple format: <text start="s" dur="s">content</text>
        if not segments:
            for match in _TEXT_SEGMENT.finditer(xml):
                text = _RUN_OF_SPACES.replace(_NEWLINE.replace(_TAG.replace(match[2], ""), " "), " ")
                text = self._decode_entities(text)
                if trim(text):
                    start = parse_float(match[1])
                    segments.append(_Segment(start if start is not None else math.nan, trim(text)))

        if not segments:
            return None

        groups = self._group_transcript_segments(segments)
        transcript = build_transcript("youtube", groups, chapters or [])
        return _Transcript(transcript.html, transcript.text, language_code)

    def _decode_entities(self, text: str) -> str:
        for entity, character in (
            ("&amp;", "&"),
            ("&lt;", "<"),
            ("&gt;", ">"),
            ("&quot;", '"'),
            ("&#39;", "'"),
            ("&apos;", "'"),
        ):
            text = text.replace(entity, character)
        text = _HEX_ENTITY.replace(text, lambda m: chr(int(m[1], 16)))
        return _DECIMAL_ENTITY.replace(text, lambda m: chr(int(m[1])))

    def _get_video_id(self) -> str:
        if self._video_id is None:
            url = parse_url(self.url)
            if url.hostname == "youtu.be":
                self._video_id = url.pathname[1:]
            elif "/shorts/" in url.pathname:
                self._video_id = url.pathname.split("/shorts/")[1].split("/")[0]
            else:
                self._video_id = url.search_param("v") or ""
        return self._video_id

    def _group_transcript_segments(self, segments: list[_Segment]) -> list[TranscriptSegment]:
        """Group raw segments into readable blocks, by speaker turn where markers exist."""
        if not segments:
            return []
        if any(_SPEAKER_MARKER.test(segment.text) for segment in segments):
            return self._group_by_speaker(segments)
        return self._group_by_sentence(segments)

    def _group_by_speaker(self, segments: list[_Segment]) -> list[TranscriptSegment]:
        """Group by speaker turn, then by sentence within each turn, tracking who speaks."""
        turns: list[_Turn] = []
        current: _Turn | None = None
        speaker_index = -1
        previous = ""

        for segment in segments:
            marker = _SPEAKER_MARKER.test(segment.text)
            text = _SPEAKER_STRIP.replace(segment.text, "")

            # A marker only starts a new turn when the previous segment ended a sentence.
            # Mid-sentence it is a false positive from the auto-captions.
            ended = (_SENTENCE_END.test(previous) or not previous) and not _TRAILING_COMMA.test(previous)

            if marker and ended:
                if current:
                    turns.append(current)
                speaker_index = (speaker_index + 1) % 2
                current = _Turn(segment.start, [_Segment(segment.start, text)], True, speaker_index)
            else:
                if not current:
                    current = _Turn(segment.start, [], False)
                current.segments.append(_Segment(segment.start, text))
            previous = text
        if current:
            turns.append(current)

        # A turn that opens with a short affirmative, such as "Mhm.", before longer text is
        # most likely two speakers that the auto-captions did not tell apart.
        self._split_affirmative_turns(turns)

        # Then split each turn into sentence groups, merging longer runs so that an interview
        # answer does not get a timestamp for every sentence.
        groups: list[TranscriptSegment] = []
        for turn in turns:
            sentences = self._group_by_sentence(turn.segments)
            if turn.speaker is not None:
                sentences = self._merge_sentence_groups_within_turn(sentences)
            for index, group in enumerate(sentences):
                groups.append(replace(group, speaker_change=index == 0 and turn.speaker_change, speaker=turn.speaker))

        return groups

    def _split_affirmative_turns(self, turns: list[_Turn]) -> None:
        """Move what follows a short affirmative into a turn of its own, for the other speaker."""
        index = 0
        while index < len(turns):
            turn = turns[index]
            index += 1
            if turn.speaker is None or not turn.segments:
                continue

            first = turn.segments[0]
            match = _AFFIRMATIVE.match(first.text)
            if not match:
                continue

            # A comma after the affirmative means the same speaker carries on.
            if _TRAILING_COMMA.test(match[0]):
                continue

            # Only split when what follows is long enough to be another speaker's answer.
            remainder = trim(first.text[len(match[0]) :])
            rest = turn.segments[1:]
            words = count_words(remainder) + sum(count_words(segment.text) for segment in rest)
            if words < 30:
                continue

            new_rest = [_Segment(first.start, remainder), *rest] if remainder else rest
            affirmative = _Turn(
                turn.start, [_Segment(first.start, match[0].rstrip(WHITESPACE))], turn.speaker_change, turn.speaker
            )
            rest_turn = _Turn(new_rest[0].start, new_rest, True, 1 if turn.speaker == 0 else 0)
            turns[index - 1 : index] = [affirmative, rest_turn]
            index += 1  # Skip the turn just inserted.

    def _merge_sentence_groups_within_turn(self, groups: list[TranscriptSegment]) -> list[TranscriptSegment]:
        if len(groups) <= 1:
            return groups

        merged: list[TranscriptSegment] = []
        current = replace(groups[0])
        first_in_turn = True

        for group in groups[1:]:
            if self._should_merge_sentence_groups(current, group, first_in_turn):
                current.text = f"{current.text} {group.text}"
                continue
            merged.append(current)
            current = replace(group)
            first_in_turn = False

        merged.append(current)
        return merged

    def _should_merge_sentence_groups(
        self, current: TranscriptSegment, next_group: TranscriptSegment, first_in_turn: bool
    ) -> bool:
        current_words = count_words(current.text)
        next_words = count_words(next_group.text)

        if self._is_short_standalone_utterance(current.text, current_words) or self._is_short_standalone_utterance(
            next_group.text, next_words
        ):
            return False
        if first_in_turn and current_words < FIRST_GROUP_MERGE_MIN_WORDS:
            return False
        if _QUESTION_END.test(current.text) or _QUESTION_END.test(next_group.text):
            return False
        if current_words + next_words > TURN_MERGE_MAX_WORDS:
            return False
        return next_group.start - current.start <= TURN_MERGE_MAX_SPAN_SECONDS

    def _is_short_standalone_utterance(self, text: str, words: int) -> bool:
        return 0 < words <= SHORT_UTTERANCE_MAX_WORDS and _SENTENCE_END.test(text)

    def _group_by_sentence(self, segments: list[_Segment]) -> list[TranscriptSegment]:
        """Group by sentence end, or by the best natural break once a group grows too long."""
        groups: list[TranscriptSegment] = []
        pending: list[_Segment] = []

        def push(chunk: list[_Segment]) -> None:
            text = trim(" ".join(segment.text for segment in chunk))
            if text:
                groups.append(TranscriptSegment(chunk[0].start, text, speaker_change=False))

        def flush_all() -> None:
            if pending:
                push(pending)
                pending.clear()

        for segment in segments:
            # YouTube often emits caption windows 10-15 seconds apart while a sentence runs on,
            # so only a very large gap counts as a break.
            if pending and segment.start - pending[-1].start > TRANSCRIPT_GROUP_GAP_SECONDS:
                flush_all()

            pending.append(segment)

            if _SENTENCE_END.test(segment.text):
                flush_all()
                continue

            if segment.start - pending[0].start >= TRANSCRIPT_MAX_GROUP_SECONDS:
                index = self._find_natural_break(pending)
                if 0 < index < len(pending):
                    push(pending[:index])
                    del pending[:index]
                else:
                    flush_all()

        flush_all()
        return groups

    def _find_natural_break(self, segments: list[_Segment]) -> int:
        """The index to break before. May split one segment in two, in ``segments`` itself."""
        if len(segments) <= 1:
            return -1

        minimum = segments[0].start + TRANSCRIPT_MAX_GROUP_SECONDS / 2

        # A sentence boundary inside the text of the last eligible segment comes first.
        for index in range(len(segments) - 1, -1, -1):
            if segments[index].start < minimum:
                break
            match = _MID_TEXT_SENTENCE_BOUNDARY.match(segments[index].text)
            if match:
                before = match[1] if match[1] is not None else match[3]
                after = match[2] if match[2] is not None else match[4]
                start = segments[index].start
                segments[index : index + 1] = [_Segment(start, before), _Segment(start, after)]
                return index + 1

        # Otherwise the largest gap, a natural pause, in the eligible range.
        best_index = -1
        best_gap = 0.0
        for index in range(1, len(segments)):
            if segments[index].start < minimum:
                continue
            gap = segments[index].start - segments[index - 1].start
            if gap >= best_gap:
                best_gap = gap
                best_index = index

        return best_index
