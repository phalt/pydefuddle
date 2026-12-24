"""Port of upstream temml's ``src/functions/verb.js``."""

from typing import Any

from pydefuddle.temml import mathml_tree
from pydefuddle.temml.define import define_function
from pydefuddle.temml.errors import ParseError


def _handler(context: Any, args: list, opt_args: list) -> Any:
    # The parser deals with \verb and \verb* directly. Reaching here means the two delimiters
    # did not match in the lexer, which LaTeX reports in the same way.
    raise ParseError("\\verb ended by end of line instead of matching delimiter")


def _make_verb(group: Any) -> str:
    """\\verb* replaces each space with an open box, \\verb with a no-break space."""
    return group.body.replace(" ", "\u2423" if group.star else "\xa0")


def _mathml_builder(group: Any, style: Any) -> Any:
    node = mathml_tree.MathNode("mtext", [mathml_tree.TextNode(_make_verb(group))])
    node.set_attribute("mathvariant", "monospace")
    return node


define_function(["\\verb"], {"numArgs": 0, "allowedInText": True}, _handler, _mathml_builder, "verb")
