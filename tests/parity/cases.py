"""Upstream's fixture pages and the output of the pinned upstream release for each of them."""

import json
import re
from dataclasses import asdict, dataclass
from functools import cache
from pathlib import Path
from typing import Any

from pydefuddle import DefuddleResult

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"
EXPECTED = HERE / "expected"

# Upstream field -> DefuddleResult field.
METADATA_FIELDS = {
    "title": "title",
    "author": "author",
    "published": "published",
    "description": "description",
    "image": "image",
    "favicon": "favicon",
    "domain": "domain",
    "language": "language",
    "site": "site_title",
    "wordCount": "word_count",
    "extractorType": "extractor_type",
    "variables": "variables",
    "schemaOrgData": "schema_org_data",
    "metaTags": "meta_tags",
}
# What pydefuddle returns where upstream leaves a field out.
_ABSENT: dict[str, Any] = {"variables": {}, "schemaOrgData": None, "metaTags": []}

_FRONTMATTER = re.compile(r'<!--\s*(\{"url":.*?\})\s*-->')


@dataclass(frozen=True)
class Case:
    name: str
    html: str
    url: str
    markdown: str
    content: str
    metadata: dict[str, Any]


def upstream_metadata(result: dict[str, Any]) -> dict[str, Any]:
    return {key: result.get(key, _ABSENT.get(key, "")) for key in METADATA_FIELDS}


def our_metadata(result: DefuddleResult) -> dict[str, Any]:
    metadata = {key: getattr(result, name) for key, name in METADATA_FIELDS.items()}
    return {**metadata, "metaTags": [asdict(tag) for tag in result.meta_tags]}


def assert_same_text(actual: str, expected: str, label: str = "") -> None:
    """Show only the first difference. pytest's own diff of two whole pages takes seconds."""
    if actual == expected:
        return
    pairs = zip(actual, expected)
    at = next((i for i, (a, b) in enumerate(pairs) if a != b), min(len(actual), len(expected)))
    window = slice(max(0, at - 60), at + 100)
    raise AssertionError(f"{label} differs at {at}\n  ours:     {actual[window]!r}\n  upstream: {expected[window]!r}")


def page_url(name: str, html: str) -> str:
    """The URL upstream's own fixture tests use."""
    m = _FRONTMATTER.search(html)
    if m and (url := json.loads(m[1]).get("url")):
        return url
    return "https://" + re.sub(r"^[a-z]+--", "", name)


def fixture_names() -> list[str]:
    return sorted(p.stem for p in FIXTURES.glob("*.html"))


@cache
def load_case(name: str) -> Case:
    html = (FIXTURES / f"{name}.html").read_text(encoding="utf-8")
    metadata = json.loads((EXPECTED / f"{name}.json").read_text(encoding="utf-8"))
    return Case(
        name=name,
        html=html,
        url=page_url(name, html),
        markdown=(EXPECTED / f"{name}.md").read_text(encoding="utf-8"),
        content=(EXPECTED / f"{name}.html").read_text(encoding="utf-8"),
        metadata=metadata,
    )
