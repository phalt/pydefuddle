"""Extractor behaviour that upstream can't confirm. tests/parity/test_extractors.py has the rest."""

import asyncio

import pytest

from pydefuddle import Defuddle, DefuddleOptions, defuddle
from pydefuddle.extractors import _base, reddit
from pydefuddle.fetch import Response

ARTICLE = "<html><head><title>T</title></head><body><article><p>Some text.</p></article></body></html>"


def test_gemini_sources_are_footnotes():
    html = """<!DOCTYPE html><title>Ferries</title><div class="conversation-container">
      <user-query><div class="query-text"><p>When?</p></div></user-query></div>
      <browse-item><a href="/a"><span class="domain">example.com</span><span class="title">A &lt;b&gt;</span></a>
      </browse-item><browse-item><a><span class="domain">no link</span></a></browse-item>
      <browse-item><p>no anchor</p></browse-item>"""
    result = defuddle(html, url="https://gemini.google.com/app/1")
    assert result.extractor_type == "gemini"
    assert "[example.com: A <b>](https://gemini.google.com/a)" in result.markdown.replace("\\", "")
    assert "no link" not in result.markdown
    assert not result.errors


def test_parse_makes_no_requests():
    async def fetch(url: str, **kwargs: object) -> Response:
        raise AssertionError("parse() must not use the network")

    options = DefuddleOptions(fetch=fetch)
    for url in ("https://www.youtube.com/watch?v=abc", "https://x.com/a/status/1", "https://c2.com/cgi/wiki?Page"):
        result = Defuddle(ARTICLE, url=url, options=options).parse()
        assert not result.errors


def test_reddit_shares_requests(monkeypatch: pytest.MonkeyPatch):
    urls: list[str] = []

    async def fetch(url: str, **kwargs: object) -> Response:
        urls.append(url)
        return Response(404, "", url)

    monkeypatch.setattr(_base, "fetch", fetch)
    reddit._request_cache.clear()

    async def run() -> None:
        url = "https://www.reddit.com/r/test/comments/abc/post/"
        await asyncio.gather(*(Defuddle(ARTICLE, url=url).parse_async() for _ in range(3)))

    asyncio.run(run())
    assert urls and len(urls) == len(set(urls))


def test_broken_extractor_falls_back_to_the_page(monkeypatch: pytest.MonkeyPatch):
    def broken(self: Defuddle, options: DefuddleOptions) -> None:
        raise RuntimeError("bad markup")

    monkeypatch.setattr(Defuddle, "_run_pipeline", broken)
    result = defuddle(ARTICLE, url="https://example.com")
    assert "Some text." in result.markdown
    assert result.errors == ["RuntimeError: bad markup"]


def test_shortened_text_can_be_written():
    text = "\U0001f600" + "x" * 47 + "\U0001f600 and more"
    turn = f'<div class="query-text">{text}</div>'
    html = f'<!DOCTYPE html><div class="conversation-container"><user-query>{turn}</user-query></div>'
    title = defuddle(html, url="https://gemini.google.com/app/1").title
    # The limit is in UTF-16 units, so it cuts the second emoji in half.
    assert title == "\U0001f600" + "x" * 47 + "\ufffd..."
