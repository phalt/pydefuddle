"""Port of upstream ``src/extractors/_base.ts``."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydefuddle.dom import Document
from pydefuddle.fetch import Fetch, fetch
from pydefuddle.utils.dom import parse_html


@dataclass
class ExtractorOptions:
    # False leaves out replies and comments.
    include_replies: bool | str = "extractors"
    language: str | None = None
    fetch: Fetch | None = None


@dataclass
class ExtractorResult:
    content_html: str = ""
    # Set to run the standard pipeline on this part of the page, in place of content_html.
    content_selector: str = ""
    variables: dict[str, str] = field(default_factory=dict)


class BaseExtractor:
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        self.document = document
        self.url = url
        self.schema_org_data = schema_org_data
        self.options = options or ExtractorOptions()

    @property
    def fetch(self) -> Fetch:
        return self.options.fetch or fetch

    def can_extract(self) -> bool:
        raise NotImplementedError

    def extract(self) -> ExtractorResult:
        raise NotImplementedError

    def prepare_document(self, doc: Document) -> None:
        """Change the pipeline's copy of the page before it reads a returned ``content_selector``."""

    def append_wrapper(self, doc: Document, attribute: str, html: str) -> None:
        """Append rendered HTML to the copy, inside a wrapper that a ``content_selector`` can find."""
        if not html or doc.body is None:
            return
        wrapper = doc.create_element("div")
        wrapper.set_attribute(attribute, "")
        wrapper.append_child(parse_html(doc, html))
        doc.body.append_child(wrapper)

    def post_title(self, author: str, site: str) -> str:
        return f"Post by {author} on {site}"

    def can_extract_async(self) -> bool:
        return False

    def prefers_async(self) -> bool:
        """True if ``extract_async`` gives better results than ``extract``, for example transcripts."""
        return False

    async def extract_async(self) -> ExtractorResult:
        return self.extract()
