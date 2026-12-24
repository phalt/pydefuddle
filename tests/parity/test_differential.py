"""Compare pydefuddle with the real upstream package on generated HTML.

Needs ``make parity-install``. Without it these tests skip, unless ``PARITY_REQUIRED`` is set,
as it is in CI. ``PARITY_CASES`` sets the number of documents, ``PARITY_SEED`` the first seed.
"""

import os
import random
from collections.abc import Iterator

import pytest

from pydefuddle import Defuddle, DefuddleResult
from pydefuddle._date import parse_date, to_iso_string
from pydefuddle.frontmatter import build_frontmatter
from pydefuddle.markdown import html_to_markdown
from pydefuddle.page import clean_markdown_content, extract_raw_markdown
from tests.parity.cases import assert_same_text, fixture_names, load_case, our_metadata, upstream_metadata
from tests.parity.html_generator import HtmlGenerator
from tests.parity.oracle import Oracle, is_available

CASES = int(os.environ.get("PARITY_CASES", "500"))
SEED = int(os.environ.get("PARITY_SEED", "0"))
URL = "https://example.com/posts/a-title"

pytestmark = pytest.mark.skipif(
    not is_available() and not os.environ.get("PARITY_REQUIRED"),
    reason="run `make parity-install` to compare with upstream",
)


@pytest.fixture(scope="module")
def oracle() -> Iterator[Oracle]:
    with Oracle() as running:
        yield running


# What upstream returns when its converter throws, for example on a kept element that contains a
# tag such as <a@b.c>. pydefuddle converts these documents, so there is nothing to compare.
UPSTREAM_CRASH = "Partial conversion completed with errors."


def _seeds(count: int) -> range:
    return range(SEED, SEED + count)


def test_converter_on_generated_html(oracle: Oracle):
    crashes = 0
    for seed in _seeds(CASES):
        html = HtmlGenerator(seed).document()
        actual, expected = html_to_markdown(html), oracle.markdown(html)
        if expected.startswith(UPSTREAM_CRASH):
            crashes += 1
        else:
            assert_same_text(actual, expected, f"seed {seed}")
    assert crashes <= CASES // 20, "upstream crashes too often for a meaningful comparison"


@pytest.mark.parametrize("name", fixture_names())
def test_converter_on_raw_page(oracle: Oracle, name: str):
    """Uncleaned pages hold markup that the pipeline usually removes before conversion."""
    html = load_case(name).html
    expected = oracle.markdown(html)
    if not expected.startswith(UPSTREAM_CRASH):
        assert_same_text(html_to_markdown(html), expected)


@pytest.mark.parametrize("kind", ["generated", "mixed"])
def test_pipeline(oracle: Oracle, kind: str):
    sources = [load_case(name).html for name in fixture_names()]
    for seed in _seeds(CASES // 5):
        generator = HtmlGenerator(seed)
        html = generator.page() if kind == "generated" else generator.mixed_page(sources)
        ours, theirs = Defuddle(html, url=URL).parse(), oracle.parse(html, URL)
        if theirs["contentMarkdown"].startswith(UPSTREAM_CRASH):
            continue
        assert_same_text(ours.markdown, theirs["contentMarkdown"], f"seed {seed}")
        assert_same_text(ours.content, theirs["content"], f"seed {seed}")
        assert our_metadata(ours) == upstream_metadata(theirs), f"seed {seed}"


def test_page_helpers(oracle: Oracle):
    r = random.Random(SEED)
    parts = [
        "# T\n",
        "\n\n\n",
        "- a **b**\n",
        "```\n",
        "[x](y) ",
        "&amp;lt;",
        "<b>x</b>",
        "<script>1</script>",
        "1. q\n",
        " ",
    ]
    words = ["word", "\u65e5\u672c", '"q"', "\n", "x\u00a0y", "\U0001f600", "\t"]
    for _ in range(CASES):
        text = "".join(r.choices(parts, k=r.randint(1, 12)))
        html = f"<body class=a>{text}</body>"
        assert extract_raw_markdown(html) == oracle.request(
            "function", module="fetch.js", fn="extractRawMarkdown", args=[html]
        )
        assert clean_markdown_content(text) == oracle.request(
            "function", module="fetch.js", fn="cleanMarkdownContent", args=[text]
        )
        description = " ".join(r.choices(words, k=r.randint(0, 500)))
        result = DefuddleResult("", "", title='a "b"\nc', site_title="S", description=description, word_count=3)
        fields = {"title": result.title, "site": "S", "description": description, "wordCount": 3}
        assert build_frontmatter(result, URL) == oracle.request(
            "function", module="frontmatter.js", fn="buildFrontmatter", args=[fields, URL]
        )


def test_dates(oracle: Oracle):
    r = random.Random(SEED)
    parts = [
        *("2024", "99", "3", "03", "15", "31", "Mar", "March", "mon,", "T", "10:30", "10:30:45", "10:30:45.123", "PM"),
        *("am", "Z", "GMT", "+0200", "-05:00", "EST", "(foo)", "at", "-", "/", ",", "2024-03-15", "2024-3-5"),
        *("3/15/2024", "15.3.2024", "th", "24:00", "T10:30:00Z", "\u65e5", "\u00a0"),
    ]
    for _ in range(CASES * 4):
        # Glued parts such as "10:3015.3.2024" can differ, but are not dates that a page holds.
        text = r.choice([" ", ", ", "\n"]).join(r.choices(parts, k=r.randint(1, 5)))
        date = parse_date(text)
        assert (date and to_iso_string(date)) == oracle.request("date", text=text), repr(text)
