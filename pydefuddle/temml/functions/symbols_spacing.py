"""Port of upstream temml's ``src/functions/symbolsSpacing.js``."""

from typing import Any

from pydefuddle.temml import mathml_tree
from pydefuddle.temml.define import define_function_builders
from pydefuddle.temml.errors import ParseError

# CSS-based spacing functions, mapped to their CSS class.
_CSS_SPACE = {"\\nobreak": "nobreak", "\\allowbreak": "allowbreak"}

# Spacing functions and symbols that are treated like a regular space character.
_REGULAR_SPACE = {
    " ": {},
    "\\ ": {},
    "~": {"className": "nobreak"},
    "\\space": {},
    "\\nobreakspace": {"className": "nobreak"},
}


def _mathml_builder(group: Any, style: Any) -> Any:
    if group.text in _REGULAR_SPACE:
        # Firefox does not render a space in a <mtext> </mtext>, so write a no-break space.
        return mathml_tree.MathNode("mtext", [mathml_tree.TextNode("\u00a0")])
    if group.text in _CSS_SPACE:
        # MathML 3.0 calls for nobreak to occur in an <mo>, not an <mtext>.
        node = mathml_tree.MathNode("mo")
        if group.text == "\\nobreak":
            node.set_attribute("linebreak", "nobreak")
        return node
    raise ParseError(f'Unknown type of space "{group.text}"')


define_function_builders("spacing", _mathml_builder)
