"""Port of upstream ``src/extractors/bbcode-data.ts``: Steam partner event announcements."""

import json
from functools import cached_property
from typing import Any

from pydefuddle._date import from_timestamp, to_iso_string
from pydefuddle.extractors._base import BaseExtractor, ExtractorResult
from pydefuddle.extractors._bbcode import bbcode_to_html


def _field(value: Any, *keys: str) -> Any:
    """``value?.a?.b``: ``None`` unless every step holds an object with that key."""
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


class BbcodeDataExtractor(BaseExtractor):
    def can_extract(self) -> bool:
        return bool(_field(self._event, "announcement_body", "body"))

    def extract(self) -> ExtractorResult:
        body = self._event["announcement_body"]
        posttime = body.get("posttime")
        return ExtractorResult(
            content_html=bbcode_to_html(body.get("body") or ""),
            variables={
                "title": body.get("headline") or self._event.get("event_name") or "",
                "author": _field(self._config("data-groupvanityinfo"), "group_name") or "",
                "published": to_iso_string(from_timestamp(float(posttime))) if posttime else "",
            },
        )

    @cached_property
    def _event(self) -> Any:
        return self._config("data-partnereventstore")

    def _config(self, attribute: str) -> Any:
        config = self.document.query_selector("#application_config")
        raw = config.get_attribute(attribute) if config is not None else None
        if not raw:
            return None
        try:
            parsed = json.loads(raw)
        except ValueError:
            return None
        return (parsed[0] if parsed else None) if isinstance(parsed, list) else parsed
