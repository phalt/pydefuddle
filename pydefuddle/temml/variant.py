"""Port of upstream temml's ``src/variant.js``."""

from typing import Any

from pydefuddle.temml.symbols import symbols
from pydefuddle.temml.utils import between, code_point_at

# TeX font commands mapped to the "mathvariant" attribute.
_FONT_MAP = {
    # styles
    "mathbf": "bold",
    "mathrm": "normal",
    "textit": "italic",
    "mathit": "italic",
    "mathnormal": "italic",
    # families
    "mathbb": "double-struck",
    "mathcal": "script",
    "mathfrak": "fraktur",
    "mathscr": "script",
    "mathsf": "sans-serif",
    "mathtt": "monospace",
}


def get_variant(group: Any, style: Any) -> str | None:
    """The math variant as a string, or ``None`` when none is required."""
    # Deal with the \textit, \textbf and other such functions.
    if style.font_family == "texttt":
        return "monospace"
    elif style.font_family == "textsc":
        return "normal"  # handled by character substitution in symbols_ord
    elif style.font_family == "textsf":
        if style.font_shape == "textit" and style.font_weight == "textbf":
            return "sans-serif-bold-italic"
        elif style.font_shape == "textit":
            return "sans-serif-italic"
        elif style.font_weight == "textbf":
            return "sans-serif-bold"
        else:
            return "sans-serif"
    elif style.font_shape == "textit" and style.font_weight == "textbf":
        return "bold-italic"
    elif style.font_shape == "textit":
        return "italic"
    elif style.font_weight == "textbf":
        return "bold"

    # Deal with the \mathit, \mathbf and other such functions.
    font = style.font
    if not font or font == "mathnormal":
        return None

    mode = group.mode
    if font == "mathit":
        return "italic"
    if font == "mathrm":
        code_point = code_point_at(group.text)
        # LaTeX \mathrm returns italic for Greek characters.
        return "italic" if between(code_point, 0x03AB, 0x03CF) else "normal"
    if font == "greekItalic":
        return "italic"
    if font == "up@greek":
        return "normal"
    if font in ("boldsymbol", "mathboldsymbol"):
        return "bold-italic"
    if font == "mathbf":
        return "bold"
    if font == "mathbb":
        return "double-struck"
    if font == "mathfrak":
        return "fraktur"
    if font in ("mathscr", "mathcal"):
        return "script"
    if font == "mathsf":
        return "sans-serif"
    if font == "mathsfit":
        return "sans-serif-italic"
    if font == "mathtt":
        return "monospace"

    text = group.text
    entry = symbols()[mode].get(text)
    if entry and entry.get("replace"):
        text = entry["replace"]

    return _FONT_MAP.get(font)
