"""pydefuddle must give the pinned upstream release's exact output on every one of upstream's own web pages."""

import asyncio
from functools import cache

import pytest

from pydefuddle import Defuddle, DefuddleOptions, DefuddleResult
from pydefuddle.fetch import Response
from pydefuddle.markdown import html_to_markdown
from tests.parity.cases import assert_same_text, fixture_names, load_case, our_metadata

NAMES = fixture_names()


async def _offline(url: str, **kwargs: object) -> Response:
    raise OSError("no network access")


@cache
def _parse(name: str) -> DefuddleResult:
    case = load_case(name)
    # The stored output comes from upstream's network-capable parse, without a network.
    return asyncio.run(Defuddle(case.html, url=case.url, options=DefuddleOptions(fetch=_offline)).parse_async())


def test_pages_are_present():
    assert len(NAMES) >= 250


@pytest.mark.parametrize("name", NAMES)
def test_converter(name: str):
    case = load_case(name)
    assert_same_text(html_to_markdown(case.content), case.markdown)


@pytest.mark.parametrize("name", NAMES)
def test_markdown(name: str):
    assert_same_text(_parse(name).markdown, load_case(name).markdown)


@pytest.mark.parametrize("name", NAMES)
def test_content(name: str):
    assert_same_text(_parse(name).content, load_case(name).content)


@pytest.mark.parametrize("name", NAMES)
def test_metadata(name: str):
    assert our_metadata(_parse(name)) == load_case(name).metadata
    # Extractors that prefer the network record its absence.
    assert set(_parse(name).errors) <= {"OSError: no network access"}
