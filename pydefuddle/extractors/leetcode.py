"""Port of upstream ``src/extractors/leetcode.ts``."""

from pydefuddle._js import js_re
from pydefuddle.extractors._base import BaseExtractor, ExtractorResult

_SITE_SUFFIX = js_re(r"/\s*[-–—]\s*LeetCode\s*$/")


class LeetCodeExtractor(BaseExtractor):
    def can_extract(self) -> bool:
        return self.document.query_selector('[data-track-load="description_content"]') is not None

    def extract(self) -> ExtractorResult:
        meta = self.document.query_selector('meta[property="og:title"]')
        og_title = (meta.get_attribute("content") if meta is not None else None) or ""
        return ExtractorResult(
            content_selector='[data-track-load="description_content"]',
            variables={"title": _SITE_SUFFIX.replace(og_title, "") or og_title, "site": "LeetCode"},
        )
