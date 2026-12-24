"""Port of upstream ``src/elements/math.full.ts``, the variant that upstream uses under Node.

Upstream also renders LaTeX to MathML with the npm package temml. Markdown reads only
``data-latex``, so this port keeps the LaTeX source as the text of the element instead.
"""

from pydefuddle.dom import Element
from pydefuddle.elements.math_base import (
    MathData,
    create_math_element,
    create_math_rules,
    get_basic_latex_from_element,
    get_mathml_from_element,
)
from pydefuddle.mathml_to_latex import convert

__all__ = ["MathData", "create_clean_math_el", "get_latex_from_element", "math_rules"]


def get_latex_from_element(el: Element) -> str | None:
    latex = get_basic_latex_from_element(el)
    if latex:
        return latex
    math_data = get_mathml_from_element(el)
    if math_data is None:
        return None
    try:
        return convert(math_data.mathml)
    except Exception:  # Upstream drops the LaTeX when the conversion fails.
        return None


create_clean_math_el = create_math_element
math_rules = create_math_rules(get_latex_from_element)
