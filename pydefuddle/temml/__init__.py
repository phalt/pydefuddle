"""Port of the npm package temml 0.13.5, which renders LaTeX to MathML.

Only ``render_to_string`` is ported, with the options upstream Defuddle passes it. The DOM
renderer and the auto-render helper are left out; of the contrib packages, the dist bundle
defines only mhchem, which is ported.
"""

from typing import Any

from pydefuddle._js import utf16
from pydefuddle.temml import environments as _environments  # noqa: F401  (registers every environment)
from pydefuddle.temml import functions as _functions  # noqa: F401  (registers every function)
from pydefuddle.temml import mhchem as _mhchem  # noqa: F401  (registers \ce and \pu)
from pydefuddle.temml.build_mathml import build_mathml
from pydefuddle.temml.dom_tree import Span
from pydefuddle.temml.dom_tree import TextNode as HtmlTextNode
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.parse_tree import parse_tree
from pydefuddle.temml.settings import Settings
from pydefuddle.temml.style import Style
from pydefuddle.temml.utils import from_utf16

__all__ = ["ParseError", "render_to_string"]

_STYLE_LEVEL_DISPLAY = 0
_STYLE_LEVEL_TEXT = 1


def _render_error(error: Exception, expression: str, settings: Settings) -> Span:
    """The invalid LaTeX as a span whose text gives the error message."""
    if settings.throw_on_error or not isinstance(error, ParseError):
        raise error
    node = Span(["temml-error"], [HtmlTextNode(expression + "\n\n" + str(error))])
    node.style["color"] = settings.error_color
    node.style["whiteSpace"] = "pre-line"
    return node


def _render_to_mathml_tree(expression: str, options: dict[str, Any] | None = None) -> Any:
    settings = Settings(options)
    try:
        tree = parse_tree(expression, settings)
        style = Style(
            level=_STYLE_LEVEL_DISPLAY if settings.display_mode else _STYLE_LEVEL_TEXT,
            max_size=settings.max_size,
        )
        return build_mathml(tree, expression, style, settings)
    except Exception as error:  # noqa: BLE001  (upstream renders any ParseError and rethrows the rest)
        return _render_error(error, expression, settings)


def render_to_string(latex: str, display_mode: bool = False) -> str:
    """The LaTeX rendered to MathML markup, as ``temml.renderToString`` returns it."""
    options = {"displayMode": display_mode, "throwOnError": False}
    return from_utf16(_render_to_mathml_tree(utf16(latex), options).to_markup())
