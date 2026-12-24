"""Port of upstream temml's ``src/replace.js``.

Chromium ignores the MathML ``mathvariant`` attribute, so temml replaces ASCII characters
with the Unicode characters that the font defines as bold, italic, double-struck and so on.
"""

from collections.abc import Callable

from pydefuddle.temml._tables import TABLES
from pydefuddle.temml.utils import between, code_point_at, from_code_point

# Code point offsets are derived from https://www.unicode.org/charts/PDF/U1D400.pdf
_OFFSET: dict[str, dict[str, Callable[[str], int]]] = {}


def _build_offsets() -> dict[str, dict[str, Callable[[str], int]]]:
    script, frak, bbb = TABLES.script, TABLES.frak, TABLES.bbb
    bold, bold_italic, boldsf, bisf = TABLES.bold, TABLES.boldItalic, TABLES.boldsf, TABLES.bisf
    return {
        "upperCaseLatin": {  # A-Z
            "normal": lambda ch: 0,
            "bold": lambda ch: 0x1D3BF,
            "italic": lambda ch: 0x1D3F3,
            "bold-italic": lambda ch: 0x1D427,
            "script": lambda ch: script.get(ch) or 0x1D45B,
            "script-bold": lambda ch: 0x1D48F,
            "fraktur": lambda ch: frak.get(ch) or 0x1D4C3,
            "fraktur-bold": lambda ch: 0x1D52B,
            "double-struck": lambda ch: bbb.get(ch) or 0x1D4F7,
            "sans-serif": lambda ch: 0x1D55F,
            "sans-serif-bold": lambda ch: 0x1D593,
            "sans-serif-italic": lambda ch: 0x1D5C7,
            "sans-serif-bold-italic": lambda ch: 0x1D63C,
            "monospace": lambda ch: 0x1D62F,
        },
        "lowerCaseLatin": {  # a-z
            "normal": lambda ch: 0,
            "bold": lambda ch: 0x1D3B9,
            "italic": lambda ch: 0x20A6 if ch == "h" else 0x1D3ED,
            "bold-italic": lambda ch: 0x1D421,
            "script": lambda ch: script.get(ch) or 0x1D455,
            "script-bold": lambda ch: 0x1D489,
            "fraktur": lambda ch: 0x1D4BD,
            "fraktur-bold": lambda ch: 0x1D525,
            "double-struck": lambda ch: 0x1D4F1,
            "sans-serif": lambda ch: 0x1D559,
            "sans-serif-bold": lambda ch: 0x1D58D,
            "sans-serif-italic": lambda ch: 0x1D5C1,
            "sans-serif-bold-italic": lambda ch: 0x1D5F5,
            "monospace": lambda ch: 0x1D629,
        },
        "upperCaseGreek": {  # A-Ω
            "normal": lambda ch: 0,
            "bold": lambda ch: 0x1D317,
            "italic": lambda ch: 0x1D351,
            # \boldsymbol actually returns upright bold for upperCaseGreek
            "bold-italic": lambda ch: 0x1D317,
            "script": lambda ch: 0,
            "script-bold": lambda ch: 0,
            "fraktur": lambda ch: 0,
            "fraktur-bold": lambda ch: 0,
            "double-struck": lambda ch: 0,
            # Unicode has no code points for regular-weight sans-serif Greek. Use bold.
            "sans-serif": lambda ch: 0x1D3C5,
            "sans-serif-bold": lambda ch: 0x1D3C5,
            "sans-serif-italic": lambda ch: 0,
            "sans-serif-bold-italic": lambda ch: 0x1D3FF,
            "monospace": lambda ch: 0,
        },
        "lowerCaseGreek": {  # α-ω
            "normal": lambda ch: 0,
            "bold": lambda ch: 0x1D311,
            "italic": lambda ch: 0x1D34B,
            "bold-italic": lambda ch: 0x1D37E if ch == "\u03d5" else 0x1D385,
            "script": lambda ch: 0,
            "script-bold": lambda ch: 0,
            "fraktur": lambda ch: 0,
            "fraktur-bold": lambda ch: 0,
            "double-struck": lambda ch: 0,
            # Unicode has no code points for regular-weight sans-serif Greek. Use bold.
            "sans-serif": lambda ch: 0x1D3BF,
            "sans-serif-bold": lambda ch: 0x1D3BF,
            "sans-serif-italic": lambda ch: 0,
            "sans-serif-bold-italic": lambda ch: 0x1D3F9,
            "monospace": lambda ch: 0,
        },
        "varGreek": {  # \varGamma, etc
            "normal": lambda ch: 0,
            "bold": lambda ch: bold.get(ch) or -51,
            "italic": lambda ch: 0,
            "bold-italic": lambda ch: bold_italic.get(ch) or 0x3A,
            "script": lambda ch: 0,
            "script-bold": lambda ch: 0,
            "fraktur": lambda ch: 0,
            "fraktur-bold": lambda ch: 0,
            "double-struck": lambda ch: 0,
            "sans-serif": lambda ch: boldsf.get(ch) or 0x74,
            "sans-serif-bold": lambda ch: boldsf.get(ch) or 0x74,
            "sans-serif-italic": lambda ch: 0,
            "sans-serif-bold-italic": lambda ch: bisf.get(ch) or 0xAE,
            "monospace": lambda ch: 0,
        },
        "numeral": {  # 0-9
            "normal": lambda ch: 0,
            "bold": lambda ch: 0x1D79E,
            "italic": lambda ch: 0,
            "bold-italic": lambda ch: 0,
            "script": lambda ch: 0,
            "script-bold": lambda ch: 0,
            "fraktur": lambda ch: 0,
            "fraktur-bold": lambda ch: 0,
            "double-struck": lambda ch: 0x1D7A8,
            "sans-serif": lambda ch: 0x1D7B2,
            "sans-serif-bold": lambda ch: 0x1D7BC,
            "sans-serif-italic": lambda ch: 0,
            "sans-serif-bold-italic": lambda ch: 0,
            "monospace": lambda ch: 0x1D7C6,
        },
    }


def variant_char(ch: str, variant: str) -> str:
    global _OFFSET
    if not _OFFSET:
        _OFFSET = _build_offsets()
    code_point = code_point_at(ch)
    if between(code_point, 0x40, 0x5B):
        block = "upperCaseLatin"
    elif between(code_point, 0x60, 0x7B):
        block = "lowerCaseLatin"
    elif between(code_point, 0x390, 0x3AA):
        block = "upperCaseGreek"
    elif 0x3B0 < code_point < 0x3CA or ch == "\u03d5":
        block = "lowerCaseGreek"
    elif 0x1D6E1 < code_point < 0x1D6FC or ch in TABLES.bold:
        block = "varGreek"
    elif 0x2F < code_point < 0x3A:
        block = "numeral"
    else:
        block = "other"
    if block == "other":
        return ch
    return from_code_point(code_point + _OFFSET[block][variant](ch))
