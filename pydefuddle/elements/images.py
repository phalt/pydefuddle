"""Port of upstream ``src/elements/images.ts``."""

import json
from typing import Any

from pydefuddle._js import js_re, parse_float, trim, utf16
from pydefuddle.constants import BLOCK_LEVEL_ELEMENTS
from pydefuddle.dom import Document, Element, Node, Text
from pydefuddle.elements._rule import ElementRule
from pydefuddle.utils.dom import is_dangerous_url, parse_html, transfer_content

_BASE64_DATA_URL = js_re(r"/^data:image\/([^;]+);base64,/")
_IMAGE_URL = js_re(r"/\.(jpg|jpeg|png|webp|gif|avif)(\?.*)?$/i")
_WIDTH = js_re(r"/\s(\d+)w/")
_DPR = js_re(r"/dpr=(\d+(?:\.\d+)?)/")
_FIRST_URL = js_re(r"/^([^\s]+)/")
_FILENAME = js_re(r"/^[\w\-\.\/\\]+\.(jpg|jpeg|png|gif|webp|svg)$/i")
_DATE = js_re(r"/^\d{4}-\d{2}-\d{2}$/")
_DIGITS = js_re(r"/^\d+$/")
_MIN_REPEATED_CAPTION_TEXT = 10
# Lazy-loading conventions, in precedence order. Other attributes are metadata.
_LAZY_IMAGE_ATTRIBUTES = {
    "src": ("data-src", "data-original", "data-lazy-src"),
    "srcset": ("data-srcset", "data-lazy-srcset"),
}


def _text(node: Node) -> str:
    return trim(node.text_content)


def _transform_picture(el: Element, doc: Document) -> Element:
    """Give the image the highest resolution that the ``<picture>`` offers."""
    sources = el.query_selector_all("source")
    img = el.query_selector("img")
    best_source = _select_best_source(sources)
    best_srcset = best_source.get_attribute("srcset") if best_source is not None else None

    if img is None:
        if best_srcset:
            new_img = doc.create_element("img")
            _apply_srcset_to_image(best_srcset, new_img)
            el.replace_children(new_img)
        return el

    best_src = None
    if best_srcset:
        best_src = extract_largest_url_from_srcset(best_srcset)
        img.set_attribute("srcset", best_srcset)
    if best_src and _is_valid_image_url(best_src):
        img.set_attribute("src", best_src)
    elif not _is_valid_image_url(img.get_attribute("src") or ""):
        first_url = extract_largest_url_from_srcset(img.get_attribute("srcset") or best_srcset or "")
        if first_url and _is_valid_image_url(first_url):
            img.set_attribute("src", first_url)

    for source in sources:
        source.remove()
    return el


def _reject_constant(name: str) -> Any:
    raise ValueError(f"not valid JSON: {name}")


def _transform_uni_image(el: Element, doc: Document) -> Element:
    figure = doc.create_element("figure")
    original = el.query_selector("img")
    if original is None:
        return figure

    src = original.get_attribute("src")
    try:
        data_loading = json.loads(original.get_attribute("data-loading") or "null", parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        data_loading = None
    desktop = data_loading.get("desktop") if isinstance(data_loading, dict) else None
    if isinstance(desktop, str) and _is_valid_image_url(desktop):
        src = desktop
    if not src or not _is_valid_image_url(src):
        return figure

    img = doc.create_element("img")
    img.set_attribute("src", src)
    alt = original.get_attribute("alt") or el.get_attribute("alt-text")
    if alt:
        img.set_attribute("alt", alt)
    figure.append_child(img)

    original_caption = el.query_selector("figcaption")
    if original_caption is not None:
        caption_text = _text(original_caption)
        if len(utf16(caption_text)) > 5:
            figcaption = doc.create_element("figcaption")
            rich_text = original_caption.query_selector(".rich-text p")
            if rich_text is not None:
                transfer_content(rich_text, figcaption)
            else:
                figcaption.text_content = caption_text
            figure.append_child(figcaption)
    return figure


def _transform_lazy_image(el: Element, doc: Document) -> Element:
    for target, attrs in _LAZY_IMAGE_ATTRIBUTES.items():
        values = [trim(el.get_attribute(attr) or "") for attr in attrs]
        source = next((v for v in values if v and not is_dangerous_url(v)), None)
        if source:
            el.set_attribute(target, source)
        for attr in attrs:
            el.remove_attribute(attr)
    # Loaded images keep this attribute, so use it only for missing or inline previews.
    src = el.get_attribute("src") or ""
    loader = trim(el.get_attribute("data-image-loader") or "")
    if loader and not is_dangerous_url(loader) and (not src or is_base64_placeholder(src) or _is_svg_data_url(src)):
        el.set_attribute("src", loader)
    el.remove_attribute("data-image-loader")
    el.class_list.remove("lazy", "lazyload")
    el.remove_attribute("data-ll-status")
    el.remove_attribute("loading")
    return el


def _transform_image_span(el: Element, doc: Document) -> Element:
    # A span with block children is a content container, not an image wrapper.
    if not _contains_image(el) or any(c.tag_name.lower() in BLOCK_LEVEL_ELEMENTS for c in el.children):
        return el
    images = _find_main_images(el)
    if not images:
        return el
    caption = _find_caption(el)
    try:
        processed = [_keep_image_link(image, _process_image_element(image, doc), el) for image in images]
    except _InvalidAttributeName:
        return el

    if caption is not None and _has_meaningful_caption(caption):
        figure = _create_figure_with_caption(processed, caption, doc)
        caption.remove()
        return figure
    return processed[0] if len(processed) == 1 else el


def _transform_figure(el: Element, doc: Document) -> Element:
    # A gallery's own figures are standardized one by one.
    if not _contains_image(el) or el.query_selector("figure") is not None:
        return el
    images = _find_main_images(el)
    caption = _find_caption(el)
    if not images or caption is None or not _has_meaningful_caption(caption):
        return el
    return _create_figure_with_caption([_keep_image_link(image, image, el) for image in images], caption, doc)


image_rules = [
    # First, so that later rules see the highest resolution
    ElementRule("picture", "picture", _transform_picture),
    ElementRule("uni-image-full-width", "figure", _transform_uni_image),
    ElementRule(
        ", ".join(
            [f"img[{attr}]" for attrs in _LAZY_IMAGE_ATTRIBUTES.values() for attr in attrs] + ["img[data-image-loader]"]
        ),
        "img",
        _transform_lazy_image,
    ),
    ElementRule("span:has(img)", "span", _transform_image_span),
    ElementRule('figure, p:has([class*="caption"])', "figure", _transform_figure),
]


def _clone(el: Element, deep: bool = True) -> Element:
    copy = el.clone_node(deep)
    assert isinstance(copy, Element)
    return copy


def _keep_image_link(original: Element, image: Element, container: Element) -> Element:
    """Wrap the image in a copy of the link it had inside the container."""
    link = original.closest("a")
    if link is None or link is container or not container.contains(link):
        return image
    copy = _clone(link, deep=False)
    copy.append_child(_clone(image))
    return copy


def _create_figure_with_caption(images: list[Element], caption: Element, doc: Document) -> Element:
    figure = doc.create_element("figure")
    for image in images:
        figure.append_child(_clone(image))
    figcaption = doc.create_element("figcaption")
    figcaption.append_child(parse_html(doc, _extract_unique_caption_content(caption)))
    figure.append_child(figcaption)
    return figure


def _apply_srcset_to_image(srcset: str, img: Element) -> None:
    img.set_attribute("srcset", srcset)
    url = extract_largest_url_from_srcset(srcset)
    if url and _is_valid_image_url(url):
        img.set_attribute("src", url)


class _InvalidAttributeName(Exception):
    pass


_NAME_START = (
    r":A-Z_a-z\u00C0-\u00D6\u00D8-\u00F6\u00F8-\u02FF\u0370-\u037D\u037F-\u1FFF\u200C\u200D"
    r"\u2070-\u218F\u2C00-\u2FEF\u3001-\uD7FF\uF900-\uFDCF\uFDF0-\uFFFD\u{10000}-\u{EFFFF}"
)
_XML_NAME = js_re(rf"^[{_NAME_START}][{_NAME_START}\-.0-9\u00B7\u0300-\u036F\u203F\u2040]*$", "u")


def _copy_attributes_except(source: Element, target: Element, exclude: tuple[str, ...]) -> None:
    for name, value in source.attributes.items():
        if name not in exclude:
            # setAttribute() throws for names such as "@click", which the HTML parser accepts.
            if not _XML_NAME.test(name):
                raise _InvalidAttributeName(name)
            target.set_attribute(name, value)


def is_base64_placeholder(src: str) -> bool:
    m = _BASE64_DATA_URL.match(src)
    # Small SVG images can be meaningful.
    if m is None or m[1] == "svg+xml":
        return False
    # 133 base64 characters hold 100 bytes.
    return len(utf16(src)) - len(utf16(m[0])) < 133


def _is_svg_data_url(src: str) -> bool:
    return src.startswith("data:image/svg+xml")


def _is_valid_image_url(src: str) -> bool:
    if src.startswith("data:") or not trim(src):
        return False
    return _IMAGE_URL.test(src) or "image" in src or "img" in src or "photo" in src


def _is_image_element(el: Element) -> bool:
    return el.tag_name.lower() in ("img", "video", "picture", "source")


def _contains_image(el: Element) -> bool:
    return _is_image_element(el) or el.query_selector("img, video, picture, source") is not None


def _find_main_images(el: Element) -> list[Element]:
    """The images in a container without placeholders. A ``<picture>`` counts as one image."""
    if _is_image_element(el):
        return [el]
    images = [
        node
        for node in el.query_selector_all("picture, img")
        if node.tag_name.lower() == "picture" or (node.closest("picture") is None and not _is_placeholder_image(node))
    ]
    if images:
        return images
    for selector in ("video", "source", "img, picture, source, video"):
        fallback = el.query_selector(selector)
        if fallback is not None:
            return [fallback]
    return []


def _is_placeholder_image(img: Element) -> bool:
    src = img.get_attribute("src") or ""
    return _is_svg_data_url(src) or is_base64_placeholder(src)


_CAPTION_SELECTOR = ", ".join(
    [
        '[class*="caption"]',
        '[class*="description"]',
        '[class*="alt"]',
        '[class*="title"]',
        '[class*="credit"]',
        '[class*="text"]',
        "[aria-label]",
        "[title]",
    ]
)
_CAPTION_CLASS_PARTS = ("caption", "credit", "text", "description")
_CAPTION_TEXT_TAGS = frozenset(["EM", "STRONG", "SPAN", "I", "B", "SMALL", "CITE"])


def _find_caption(el: Element) -> Element | None:
    figcaption = el.query_selector("figcaption")
    if figcaption is not None:
        return figcaption

    for candidate in el.query_selector_all(_CAPTION_SELECTOR):
        if not _is_image_element(candidate) and _text(candidate):
            return candidate

    images = el.query_selector_all("img")
    alt = images[0].get_attribute("alt") if images else None
    if alt and trim(alt):
        caption = (el.owner_document or Document()).create_element("div")
        caption.text_content = alt
        return caption

    if el.parent_element is not None:
        for sibling in el.parent_element.children:
            if (
                sibling is not el
                and any(part in cls for cls in sibling.class_list for part in _CAPTION_CLASS_PARTS)
                and _text(sibling)
            ):
                return sibling

    # <p><img><em>caption</em></p>
    for img in images:
        following = img.next_element_sibling
        while following is not None:
            if following.tag_name in _CAPTION_TEXT_TAGS and _text(following):
                return following
            following = following.next_element_sibling

    for img in images:
        if img.parent_element is not None:
            for text_el in img.parent_element.query_selector_all("em, strong, span, i, b, small, cite"):
                if _text(text_el):
                    return text_el
    return None


def _extract_unique_caption_content(caption: Element) -> str:
    """The caption's HTML, or only its text if it repeats text or holds images."""
    texts: list[str] = []
    seen: set[str] = set()
    repeats_text = False
    for node in caption.descendants():
        if not isinstance(node, Text):
            continue
        text = _text(node)
        if text in seen:
            repeats_text = True
        elif text:
            texts.append(text)
            # Separators such as ", " repeat in ordinary captions.
            if len(utf16(text)) >= _MIN_REPEATED_CAPTION_TEXT:
                seen.add(text)

    if not repeats_text and caption.query_selector("img, picture, video, figure") is None:
        return trim(caption.inner_html)
    return " ".join(texts) if texts else caption.inner_html


def _has_meaningful_caption(caption: Element) -> bool:
    text = _text(caption)
    if len(utf16(text)) < 10 or text.startswith(("http://", "https://")):
        return False
    return not (_FILENAME.test(text) or _DIGITS.test(text) or _DATE.test(text))


def _process_image_element(el: Element, doc: Document) -> Element:
    tag = el.tag_name.lower()
    if tag == "img":
        return _process_img_element(el, doc)
    if tag == "picture":
        img = el.query_selector("img")
        return _process_img_element(img, doc) if img is not None else _clone(el)
    if tag == "source":
        return _process_source_element(el, doc)
    return _clone(el)


def _process_img_element(el: Element, doc: Document) -> Element:
    parent = el.parent_element
    if (
        _is_placeholder_image(el)
        and parent is not None
        and any(source.get_attribute("data-srcset") for source in parent.query_selector_all("source"))
    ):
        new_img = doc.create_element("img")
        data_src = el.get_attribute("data-src")
        if data_src and not _is_svg_data_url(data_src):
            new_img.set_attribute("src", data_src)
        _copy_attributes_except(el, new_img, ("src",))
        return new_img
    return _clone(el)


def _process_source_element(el: Element, doc: Document) -> Element:
    new_img = doc.create_element("img")
    srcset = el.get_attribute("srcset")
    if srcset:
        _apply_srcset_to_image(srcset, new_img)

    parent = el.parent_element
    if parent is None:
        return new_img
    related = next(
        (
            img
            for img in parent.query_selector_all("img")
            if img.get_attribute("src") and not _is_placeholder_image(img)
        ),
        None,
    )
    src_attr = "src"
    if related is None:
        related, src_attr = parent.query_selector("img[data-src]"), "data-src"
    if related is not None:
        _copy_attributes_except(related, new_img, ("src", "srcset"))
        if not _is_valid_image_url(new_img.get_attribute("src") or ""):
            src = related.get_attribute(src_attr)
            if src and _is_valid_image_url(src):
                new_img.set_attribute("src", src)
    return new_img


_SRCSET_ENTRY = js_re(r"/(.+?)\s+(\d+(?:\.\d+)?)[wx]/g")
_LEADING_COMMA = js_re(r"/^,\s*/")


def extract_largest_url_from_srcset(srcset: str) -> str | None:
    """The URL with the largest width or density descriptor.

    Entries are found by their descriptors, because URLs can contain commas.
    """
    srcset = trim(srcset)
    if not srcset:
        return None
    best_url = None
    best_size = -1.0
    for i, m in enumerate(_SRCSET_ENTRY.finditer(srcset)):
        url = trim(m[1])
        if i > 0:
            url = _LEADING_COMMA.replace(url, "")
        if not url or _is_svg_data_url(url):
            continue
        size = parse_float(m[2]) or 0.0
        if size > best_size:
            best_size, best_url = size, url
    if best_url:
        return best_url

    first = _FIRST_URL.match(srcset)
    return first[1] if first and not _is_svg_data_url(first[1]) else None


def _select_best_source(sources: list[Element]) -> Element | None:
    if not sources:
        return None
    if len(sources) == 1:
        return sources[0]
    # The default source has no media query.
    for source in sources:
        if not source.has_attribute("media"):
            return source

    best = sources[0]
    max_resolution = 0.0
    for source in sources:
        srcset = source.get_attribute("srcset") or ""
        width, dpr = _WIDTH.match(srcset), _DPR.match(srcset)
        if width:
            resolution = int(width[1]) * (float(dpr[1]) if dpr else 1)
            if resolution > max_resolution:
                max_resolution, best = resolution, source
    return best
