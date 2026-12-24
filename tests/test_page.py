import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from pydefuddle.page import FetchError, clean_markdown_content, decode_html, fetch_page, initial_user_agent, proxy_url

PAGES = {
    "/ok": (200, "text/html; charset=iso-8859-1", "caf\u00e9 \u201cq\u201d".encode("cp1252")),
    "/pdf": (200, "application/pdf", b"%PDF"),
    "/missing": (404, "text/html", b"no"),
    "/big": (200, "text/html", b"x" * (5 * 1024 * 1024 + 1)),
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/moved":
            self.send_response(302)
            self.send_header("Location", "/ok")
            self.end_headers()
            return
        status, content_type, body = PAGES[self.path]
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.end_headers()
        try:
            self.wfile.write(body)
        except ConnectionError:
            pass

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    http = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{http.server_port}"
    http.shutdown()
    http.server_close()


@pytest.mark.parametrize("path", ["/ok", "/moved"])
def test_fetch_page(server: str, path: str):
    assert fetch_page(server + path, "test") == "caf\u00e9 \u201cq\u201d"


@pytest.mark.parametrize(
    ("path", "message"), [("/pdf", "Not an HTML page"), ("/missing", "404"), ("/big", "too large")]
)
def test_fetch_page_errors(server: str, path: str, message: str):
    with pytest.raises(FetchError, match=message):
        fetch_page(server + path, "test")


@pytest.mark.parametrize(
    ("body", "content_type", "expected"),
    [
        ("\u00e9".encode(), "text/html", "\u00e9"),
        (b"\x93a\x94 \x81", "text/html", "\u201ca\u201d \x81"),
        (b'<meta charset="shift_jis">' + "\u65e5".encode("cp932"), "text/html", '<meta charset="shift_jis">\u65e5'),
        (b"\xef\xbb\xbfa", "text/html; charset=utf-8", "a"),
    ],
)
def test_charset(body: bytes, content_type: str, expected: str):
    assert decode_html(body, content_type) == expected


def test_proxy():
    env = {"HTTP_PROXY": "http://p:1", "NO_PROXY": "internal.test, .corp"}
    assert proxy_url("https://example.com", env) == "http://p:1"
    assert proxy_url("https://a.internal.test/x", env) is None
    assert proxy_url("https://corp", env) is None
    assert proxy_url("https://example.com", {}) is None


def test_user_agent():
    assert initial_user_agent("https://gist.github.com/a").endswith(" bot")
    assert not initial_user_agent("https://notgithub.com").endswith(" bot")


def test_clean_markdown_keeps_code():
    text = "# Title\n\na &amp; b\n\n\n\nc\n\n```\nx\n\n\n\ny\n```"
    assert clean_markdown_content(text) == "a & b\n\nc\n\n```\nx\n\n\n\ny\n```"
