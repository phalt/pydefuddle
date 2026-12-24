from dataclasses import dataclass, field
from typing import Any

from pydefuddle.fetch import Fetch


@dataclass
class DefuddleOptions:
    debug: bool = False
    markdown: bool = True
    content_selector: str | None = None
    remove_exact_selectors: bool = True
    remove_partial_selectors: bool = True
    remove_hidden_elements: bool = True
    remove_low_scoring: bool = True
    remove_small_images: bool = True
    remove_content_patterns: bool = True
    remove_images: bool = False
    standardize: bool = True
    # False leaves out replies and comments on the sites that have an extractor.
    include_replies: bool | str = "extractors"
    # The preferred language of transcripts, as a BCP 47 code.
    language: str | None = None
    # parse_async() only: allow network requests, and the function that makes them.
    use_async: bool = True
    fetch: Fetch | None = None
    # Fill in DefuddleResult.profile.
    profile: bool = False


@dataclass
class DebugRemoval:
    """One removed element. ``name`` is the pipeline step."""

    name: str
    selector: str = ""
    reason: str = ""
    count: int = 1
    text: str = ""


@dataclass
class MetaTagItem:
    name: str | None
    property: str | None
    content: str


@dataclass
class DefuddleResult:
    content: str
    markdown: str
    title: str = ""
    author: str = ""
    published: str = ""
    description: str = ""
    image: str = ""
    favicon: str = ""
    domain: str = ""
    language: str = ""
    site_title: str = ""
    word_count: int = 0
    parse_time: float = 0.0
    # The site extractor that handled the page, such as "reddit".
    extractor_type: str = ""
    # Extra values from the site extractor, such as "transcript".
    variables: dict[str, str] = field(default_factory=dict)
    schema_org_data: Any = None
    meta_tags: list[MetaTagItem] = field(default_factory=list)
    # Errors that extraction recovered from.
    errors: list[str] = field(default_factory=list)
    # With the debug option: a selector for the main content, and each removed element.
    content_selector: str = ""
    debug: list[DebugRemoval] | None = None
    # With the profile option: milliseconds for each step.
    profile: dict[str, float] | None = None
