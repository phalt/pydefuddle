"""Port of upstream temml's ``src/parseTree.js``."""

from typing import Any

from pydefuddle.temml._nodes import Node
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.parser import Parser


def parse_tree(to_parse: str, settings: Any) -> list:
    """The expression parsed, with a \\tag wrapped around the tree when there is one."""
    if not isinstance(to_parse, str):
        raise TypeError("Temml can only parse string typed expression")
    try:
        parser = Parser(to_parse, settings)
        # Blank out any \df@tag to avoid spurious "Duplicate \tag" errors
        parser.gullet.macros.current.pop("\\df@tag", None)

        tree = parser.parse()
    except Exception as error:
        if str(error) == "ParseError:  Unmatched delimiter":
            # Give up on wrapping delimiter pairs in an <mrow>; put each delimiter in an <mo>.
            settings.wrap_delimiter_pairs = False
            parser = Parser(to_parse, settings)
            parser.gullet.macros.current.pop("\\df@tag", None)
            tree = parser.parse()
        else:
            raise

    # LaTeX ignores a \tag placed outside an AMS environment.
    if not (len(tree) > 0 and tree[0].type and tree[0].type == "array" and tree[0].addEqnNum):
        # \tag sets the \df@tag macro, so parse the tag separately and wrap the tree.
        if parser.gullet.macros.get("\\df@tag"):
            if not settings.display_mode:
                raise ParseError("\\tag works only in display mode")
            parser.gullet.feed("\\df@tag")
            tree = [Node(type="tag", mode="text", body=tree, tag=parser.parse())]

    return tree
