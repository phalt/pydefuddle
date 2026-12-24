"""Port of upstream temml's ``src/Settings.js``."""

import math
from typing import Any

from pydefuddle.temml.utils import protocol_from_url


class Settings:
    """The options of one render, with upstream's defaults for the ones left out."""

    def __init__(self, options: dict[str, Any] | None = None):
        options = options or {}

        def deflt(key: str, default: Any) -> Any:
            return options[key] if key in options else default

        self.display_mode = deflt("displayMode", False)
        self.annotate = deflt("annotate", False)
        self.leqno = deflt("leqno", False)
        self.throw_on_error = deflt("throwOnError", False)
        self.error_color = deflt("errorColor", "#b22222")
        self.macros = deflt("macros", None) or {}
        self.wrap = deflt("wrap", "none")
        self.xml = deflt("xml", False)
        self.color_is_text_color = deflt("colorIsTextColor", False)
        self.strict = deflt("strict", False)
        self.trust = deflt("trust", False)
        max_size = deflt("maxSize", None)
        self.max_size = max_size if isinstance(max_size, list) else [math.inf, math.inf]
        self.max_expand = max(0, deflt("maxExpand", 1000))
        self.wrap_delimiter_pairs = True

    def is_trusted(self, context: dict[str, Any]) -> bool:
        """Whether potentially dangerous input, such as a URL, may be used."""
        if context.get("url") and not context.get("protocol"):
            protocol = protocol_from_url(context["url"])
            if protocol is None:
                return False
            context["protocol"] = protocol
        trust = self.trust(context) if callable(self.trust) else self.trust
        return bool(trust)
