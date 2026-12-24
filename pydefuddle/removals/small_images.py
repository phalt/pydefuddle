"""Port of upstream ``src/removals/small-images.ts``."""

from math import inf

from pydefuddle._js import js_re, parse_float, parse_int
from pydefuddle.dom import Document, Element
from pydefuddle.elements.images import is_base64_placeholder
from pydefuddle.elements.math_base import LOOKS_LIKE_LATEX_RE

_MIN_DIMENSION = 33
_STYLE_WIDTH = js_re(r"/width\s*:\s*(\d+)/")
_STYLE_HEIGHT = js_re(r"/height\s*:\s*(\d+)/")
# Matches width hints in CDN image URLs: ?w=48, &width=48, /w:48/, /width:48/
_URL_WIDTH = js_re(r"/(?:width[=:/]|[/,?&]w[_:=])(\d+)/")
_VIEW_BOX_SEPARATOR = js_re(r"/[\s,]+/")
_SRCSET_1X = js_re(r"/(\S+)\s+1x/")


def get_element_identifier(element: Element) -> str | None:
    tag = element.tag_name.lower()
    if tag == "img":
        for name, prefix in (
            ("data-src", "src"),
            ("src", "src"),
            ("srcset", "srcset"),
            ("data-srcset", "srcset"),
        ):
            if value := element.get_attribute(name):
                return f"{prefix}:{value}"
    if element.id:
        return f"id:{element.id}"
    if tag == "svg" and (view_box := element.get_attribute("viewBox")):
        return f"viewBox:{view_box}"
    if element.class_name:
        return f"class:{element.class_name}"
    return None


def _dimensions(element: Element) -> tuple[list[float], list[float]]:
    """Known positive widths and heights."""
    style = element.get_attribute("style") or ""
    style_width = _STYLE_WIDTH.match(style)
    style_height = _STYLE_HEIGHT.match(style)
    widths = [parse_int(element.get_attribute("width")), parse_int(style_width[1]) if style_width else None]
    heights = [parse_int(element.get_attribute("height")), parse_int(style_height[1]) if style_height else None]
    if element.tag_name.lower() == "svg":
        parts = _VIEW_BOX_SEPARATOR.split(element.get_attribute("viewBox") or "")
        if len(parts) == 4:
            widths.append(parse_float(parts[2]))
            heights.append(parse_float(parts[3]))
    return [w for w in widths if w and w > 0], [h for h in heights if h and h > 0]


def _is_math_image(element: Element) -> bool:
    return bool(
        LOOKS_LIKE_LATEX_RE.test(element.get_attribute("alt") or "")
        or "latex" in element.class_list
        or "tex" in element.class_list
        or element.get_attribute("data-latex")
        or element.get_attribute("data-math")
    )


def find_small_images(doc: Document, debug: bool = False) -> set[str]:
    """Identifiers of ``img`` and ``svg`` elements that are smaller than 33px."""
    small_images: set[str] = set()
    for element in doc.query_selector_all("img, svg"):
        is_img = element.tag_name.lower() == "img"
        widths, heights = _dimensions(element)
        if not widths and not heights and is_img:
            # Images served at 32px or less through CDN parameters, such as "?w=32 1x", are icons.
            one_x = _SRCSET_1X.match(element.get_attribute("srcset") or "")
            hint = _URL_WIDTH.match(one_x[1]) if one_x else None
            url_width = parse_int(hint[1]) if hint else None
            if url_width:
                widths.append(url_width)

        if min(widths, default=inf) >= _MIN_DIMENSION and min(heights, default=inf) >= _MIN_DIMENSION:
            continue
        if is_img and _is_math_image(element):
            continue
        if identifier := get_element_identifier(element):
            small_images.add(identifier)
    return small_images


_ALTERNATIVE_SOURCES = ("srcset", "data-src", "data-srcset", "data-lazy-src", "data-original")


def _is_unresolvable(img: Element) -> bool:
    """True for images with no source, or with only a base64 placeholder."""
    if any(img.get_attribute(name) for name in _ALTERNATIVE_SOURCES):
        return False
    src = img.get_attribute("src")
    if not src:
        return True
    # The picture transform resolves images in <picture> from the <source> srcsets.
    return img.closest("picture") is None and is_base64_placeholder(src)


def remove_small_images(doc: Document, small_images: set[str], debug: bool = False) -> None:
    for tag in ("img", "svg"):
        for element in doc.get_elements_by_tag_name(tag):
            if (tag == "img" and _is_unresolvable(element)) or get_element_identifier(element) in small_images:
                element.remove()
