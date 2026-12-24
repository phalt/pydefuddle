"""pydefuddle must give the pinned upstream release's exact output on upstream's own fixture pages."""

from collections.abc import Callable
from functools import cache

import pytest

from pydefuddle import Defuddle, DefuddleResult
from pydefuddle.markdown import html_to_markdown
from tests.parity.cases import METADATA_FIELDS, assert_same_text, fixture_names, load_case

NAMES = fixture_names()

# Known gaps are strict expected failures: a page that starts to match must leave its list.

# Upstream uses a site extractor here, and the generic pipeline gives the same Markdown.
MATCHES_WITHOUT_EXTRACTOR = {"issues--161-x-status-url-author", "issues--263-buttons-in-paragraphs"}

# Upstream renders LaTeX to MathML with temml, and counts the words in the MathML too.
WORD_COUNT_INCLUDES_MATHML = {
    "general--cp4space-jordan-algebra",
    "math--katex-data-math",
    "math--latex-image-services",
    "math--mathjax-tex-scripts",
    "math--small-equation-image",
    "math--wikipedia-mathml",
}


@cache
def _parse(name: str) -> DefuddleResult:
    case = load_case(name)
    return Defuddle(case.html, url=case.url).parse()


def _missing_extractor(name: str) -> str:
    extractor = load_case(name).extractor
    if not extractor or name in MATCHES_WITHOUT_EXTRACTOR:
        return ""
    return f"the upstream site extractor {extractor!r} is not ported"


def _params(names: list[str], gap: Callable[[str], str]) -> list:
    return [
        pytest.param(name, marks=pytest.mark.xfail(reason=gap(name), strict=True) if gap(name) else ())
        for name in names
    ]


GENERIC_NAMES = [name for name in NAMES if not load_case(name).extractor]


def test_fixtures_are_present():
    assert len(NAMES) >= 250


@pytest.mark.parametrize("name", NAMES)
def test_converter(name: str):
    case = load_case(name)
    assert_same_text(html_to_markdown(case.content), case.markdown)


@pytest.mark.parametrize("name", _params(NAMES, _missing_extractor))
def test_markdown(name: str):
    assert_same_text(_parse(name).markdown, load_case(name).markdown)


@pytest.mark.parametrize("name", GENERIC_NAMES)
def test_metadata(name: str):
    expected = {key: value for key, value in load_case(name).metadata.items() if key != "wordCount"}
    assert {key: getattr(_parse(name), METADATA_FIELDS[key]) for key in expected} == expected


@pytest.mark.parametrize(
    "name", _params(GENERIC_NAMES, lambda n: "temml is not ported" if n in WORD_COUNT_INCLUDES_MATHML else "")
)
def test_word_count(name: str):
    assert _parse(name).word_count == load_case(name).metadata["wordCount"]
