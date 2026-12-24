"""Port of upstream temml's ``src/Style.js``."""

from __future__ import annotations

from typing import Any

_SUB_OR_SUP_LEVEL = [2, 2, 3, 3]


class Style:
    """The math style the MathML builder carries. Treat as immutable; use the ``with_*`` methods."""

    __slots__ = ("level", "color", "font", "font_family", "font_size", "font_weight", "font_shape", "max_size")

    def __init__(self, **data: Any):
        # level 0 to 3 is displaystyle, textstyle, scriptstyle and scriptscriptstyle.
        self.level = data.get("level")
        self.color = data.get("color")
        # A font family applies to a group of fonts, a font to one of them.
        self.font = data.get("font") or ""
        self.font_family = data.get("font_family") or ""
        self.font_size = data.get("font_size") or 1.0
        self.font_weight = data.get("font_weight") or ""
        self.font_shape = data.get("font_shape") or ""
        self.max_size = data.get("max_size")

    def extend(self, **extension: Any) -> Style:
        data = {
            "level": self.level,
            "color": self.color,
            "font": self.font,
            "font_family": self.font_family,
            "font_size": self.font_size,
            "font_weight": self.font_weight,
            "font_shape": self.font_shape,
            "max_size": self.max_size,
        }
        data.update(extension)
        return Style(**data)

    def with_level(self, n: int) -> Style:
        return self.extend(level=n)

    def increment_level(self) -> Style:
        return self.extend(level=min(self.level + 1, 3))

    def in_sub_or_sup(self) -> Style:
        return self.extend(level=_SUB_OR_SUP_LEVEL[self.level])

    def with_color(self, color: str) -> Style:
        return self.extend(color=color)

    def with_font(self, font: str) -> Style:
        return self.extend(font=font)

    def with_text_font_family(self, font_family: str) -> Style:
        return self.extend(font_family=font_family, font="")

    def with_font_size(self, num: float) -> Style:
        return self.extend(font_size=num)

    def with_text_font_weight(self, font_weight: str) -> Style:
        return self.extend(font_weight=font_weight, font="")

    def with_text_font_shape(self, font_shape: str) -> Style:
        return self.extend(font_shape=font_shape, font="")

    def get_color(self) -> str | None:
        return self.color
