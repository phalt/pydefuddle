"""Fetch web pages. Port of upstream ``src/fetch.ts``."""

import codecs
import os
from collections.abc import Mapping
from importlib.metadata import version

import httpx

from pydefuddle._js import js_re, trim
from pydefuddle._url import InvalidURL, parse_url
from pydefuddle.utils.code_fences import transform_outside_code_fences

MAX_SIZE = 5 * 1024 * 1024
TIMEOUT = 10.0
DEFAULT_USER_AGENT = f"Mozilla/5.0 (compatible; pydefuddle/{version('pydefuddle')})"
BOT_USER_AGENT = DEFAULT_USER_AGENT + " bot"
# These sites give bots a page with its content, and browsers a page that needs JavaScript.
_BOT_DOMAINS = ("github.com",)


class FetchError(Exception):
    """The page can't be used. The message is for the user."""


def initial_user_agent(url: str) -> str:
    try:
        host = parse_url(url).hostname or ""
    except InvalidURL:
        return DEFAULT_USER_AGENT
    is_bot_domain = any(host == domain or host.endswith("." + domain) for domain in _BOT_DOMAINS)
    return BOT_USER_AGENT if is_bot_domain else DEFAULT_USER_AGENT


def proxy_url(url: str, env: Mapping[str, str] = os.environ) -> str | None:
    """The proxy for ``url``. HTTPS requests also use ``HTTP_PROXY``, which httpx doesn't do."""
    names = ["HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"]
    if url.startswith("https:"):
        names = ["HTTPS_PROXY", "https_proxy", *names]
    proxy = next((env[name] for name in names if env.get(name)), None)
    if proxy is None:
        return None
    host = parse_url(url).hostname or ""
    for pattern in env.get("NO_PROXY", env.get("no_proxy", "")).split(","):
        pattern = pattern.strip()
        if pattern == "*" or (pattern and (host == pattern.lstrip(".") or host.endswith("." + pattern.lstrip(".")))):
            return None
    return proxy


def fetch_page(url: str, user_agent: str, language: str | None = None) -> str:
    headers = {"User-Agent": user_agent, "Accept": "text/html,application/xhtml+xml"}
    if language:
        headers["Accept-Language"] = language
    try:
        with (
            httpx.Client(proxy=proxy_url(url), timeout=TIMEOUT, follow_redirects=True, max_redirects=10) as client,
            client.stream("GET", url, headers=headers) as response,
        ):
            if not response.is_success:
                raise FetchError(f"Failed to fetch: {response.status_code} {response.reason_phrase}")
            content_type = response.headers.get("content-type", "")
            if "text/html" not in content_type and "application/xhtml+xml" not in content_type:
                raise FetchError(f"Not an HTML page (content-type: {content_type})")
            length = response.headers.get("content-length", "")
            if length.isdigit() and int(length) > MAX_SIZE:
                raise FetchError(f"Page too large ({round(int(length) / 1024 / 1024)}MB, max 5MB)")
            body = bytearray()
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > MAX_SIZE:
                    raise FetchError("Page too large (max 5MB)")
    except httpx.TimeoutException as error:
        raise FetchError(f"Timed out fetching page after {TIMEOUT:.0f}s") from error
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        raise FetchError(f"Failed to fetch: {error}") from error
    return decode_html(bytes(body), content_type)


_HEADER_CHARSET = js_re(r"""/charset=["']?([^\s;,"']+)/i""")
_META_CHARSET = js_re(r"""/<meta[^>]+charset=["']?([^\s"';>]+)/i""")
_META_HTTP_EQUIV = js_re(r"""/<meta[^>]+content=["'][^"']*charset=([^\s"';]+)/i""")

# Browsers read these labels as the larger Windows encoding.
_BROWSER_ENCODINGS = {
    "iso8859-1": "windows-1252",
    "ascii": "windows-1252",
    "cp1252": "windows-1252",
    "iso8859-9": "cp1254",
    "iso8859-11": "cp874",
    "gb2312": "gb18030",
    "gbk": "gb18030",
    "shift_jis": "cp932",
    "euc_kr": "cp949",
    "big5": "big5hkscs",
    "utf-8": "utf-8-sig",
    "utf-16": "utf-16-le",
}


def _detect_charset(body: bytes, content_type: str) -> str:
    head = body[:1024].decode("latin-1")
    for pattern, text in ((_HEADER_CHARSET, content_type), (_META_CHARSET, head), (_META_HTTP_EQUIV, head)):
        if m := pattern.match(text):
            return m[1].lower()
    return "utf-8" if _looks_like_utf8(body[:8192]) else "windows-1252"


def _looks_like_utf8(head: bytes) -> bool:
    i = 0
    while i < len(head):
        byte = head[i]
        if 0x80 <= byte <= 0x9F:
            return False
        if 0xC0 <= byte <= 0xF7:
            size = 2 if byte < 0xE0 else 3 if byte < 0xF0 else 4
            # The last character can be cut.
            if any(b & 0xC0 != 0x80 for b in head[i + 1 : i + size]):
                return False
            i += size - 1
        i += 1
    return True


def decode_html(body: bytes, content_type: str) -> str:
    charset = _detect_charset(body, content_type)
    try:
        name = codecs.lookup(charset).name
    except LookupError as error:
        raise FetchError(f"Unknown charset: {charset}") from error
    name = _BROWSER_ENCODINGS.get(name, name)
    if name == "windows-1252":
        # Browsers keep the five bytes that the encoding leaves undefined.
        return "".join(_WINDOWS_1252[byte] for byte in body)
    return body.decode(name, "replace")


_WINDOWS_1252 = [bytes([i]).decode("cp1252", "ignore") or chr(i) for i in range(256)]

_BODY = js_re(r"/<body[^>]*>([\s\S]*?)<\/body>/i")
_HIDDEN_ELEMENT = js_re(r"/<(script|style|noscript)[^>]*>[\s\S]*?<\/\1>/gi")
_TAG = js_re(r"/<[^>]+>/g")
_MARKDOWN_SIGNS = [
    js_re(literal)
    for literal in (
        r"/^#{1,6}\s+\S/m",
        r"/\*\*[^*\n]+\*\*/m",
        r"/\[[^\]]+\]\([^)]+\)/m",
        r"/^\s*[-*+]\s+\S/m",
        r"/^\s*\d+\.\s+\S/m",
        r"/^>\s+\S/m",
        r"/```/m",
    )
]


def extract_raw_markdown(html: str) -> str | None:
    """The Markdown that some sites, such as Obsidian Publish, send to bots as plain text in the body.

    HTML parsing would destroy its white space.
    """
    body = _BODY.match(html)
    if not body:
        return None
    text = trim(_TAG.replace(_HIDDEN_ELEMENT.replace(body[1], ""), ""))
    return text if sum(sign.test(text) for sign in _MARKDOWN_SIGNS) >= 2 else None


_TITLE = js_re(r"/^# .+\n+/")
_BLANK_LINES = js_re(r"/\n{3,}/g")


def clean_markdown_content(text: str) -> str:
    for entity, char in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&#39;", "'")):
        text = text.replace(entity, char)
    text = _TITLE.replace(trim(text), "")
    return trim(transform_outside_code_fences(text, lambda part: _BLANK_LINES.replace(part, "\n\n")))
