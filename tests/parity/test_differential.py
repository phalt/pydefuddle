"""Compare pydefuddle with the real upstream package on generated HTML.

Needs ``make parity-install``. Without it these tests skip, unless ``PARITY_REQUIRED`` is set,
as it is in CI. ``PARITY_CASES`` sets the number of documents, ``PARITY_SEED`` the first seed.
"""

import os
from collections.abc import Iterator

import pytest

from pydefuddle import Defuddle
from pydefuddle.markdown import html_to_markdown
from tests.parity.cases import METADATA_FIELDS, assert_same_text, fixture_names, load_case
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
        # Upstream also counts the words in the MathML that temml renders from LaTeX.
        skipped = {"wordCount"} if "data-latex" in theirs["content"] else set()
        fields = METADATA_FIELDS.keys() - skipped
        metadata = {key: getattr(ours, METADATA_FIELDS[key]) for key in fields}
        assert metadata == {key: theirs[key] for key in fields}, f"seed {seed}"
