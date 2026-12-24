"""Port of upstream ``src/elements/math.full.ts``, the variant that upstream uses under Node."""

from pydefuddle.dom import Document, Element
from pydefuddle.elements.math_base import (
    MathData,
    create_math_element,
    create_math_rules,
    get_basic_latex_from_element,
    get_mathml_from_element,
)
from pydefuddle.mathml_to_latex import convert
from pydefuddle.temml import render_to_string
from pydefuddle.utils.dom import parse_html

__all__ = ["MathData", "create_clean_math_el", "get_latex_from_element", "latex_to_mathml", "math_rules"]


def get_latex_from_element(el: Element) -> str | None:
    latex = get_basic_latex_from_element(el)
    if latex:
        return latex
    math_data = get_mathml_from_element(el)
    if math_data is None or not math_data.mathml:
        return None
    try:
        return convert(math_data.mathml)
    except Exception:  # Upstream drops the LaTeX when the conversion fails.
        return None


def latex_to_mathml(latex: str, is_block: bool, doc: Document) -> Element | None:
    try:
        mathml = render_to_string(latex, is_block)
        return parse_html(doc, mathml).query_selector("math")
    except Exception:  # Upstream drops the MathML when temml fails.
        return None


def create_clean_math_el(math_data: MathData | None, latex: str | None, is_block: bool, doc: Document) -> Element:
    return create_math_element(math_data, latex, is_block, doc, latex_to_mathml)


math_rules = create_math_rules(get_latex_from_element, latex_to_mathml)
