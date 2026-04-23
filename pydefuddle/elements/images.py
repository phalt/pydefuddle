import re

from bs4 import BeautifulSoup, Tag

from pydefuddle.constants import MIN_IMAGE_DIMENSION

_LATEX_PATTERN = re.compile(r"\\[a-zA-Z]{2,}|\$.*?\$|\\frac|\\sqrt", re.I)
_BASE64_PATTERN = re.compile(r"^data:image", re.I)
_PLACEHOLDER_SVG = re.compile(r"^data:image/svg", re.I)


def _parse_dimension(val: str) -> int | None:
    if not val:
        return None
    try:
        return int(re.sub(r"px$", "", val.strip()))
    except ValueError:
        return None


def _is_too_small(tag: Tag) -> bool:
    width = _parse_dimension(str(tag.get("width", "") or ""))
    height = _parse_dimension(str(tag.get("height", "") or ""))

    style = str(tag.get("style", "") or "")
    if not width:
        m = re.search(r"width\s*:\s*(\d+)px", style, re.I)
        if m:
            width = int(m.group(1))
    if not height:
        m = re.search(r"height\s*:\s*(\d+)px", style, re.I)
        if m:
            height = int(m.group(1))

    if width is not None and width < MIN_IMAGE_DIMENSION:
        return True
    if height is not None and height < MIN_IMAGE_DIMENSION:
        return True
    return False


def _is_math_image(tag: Tag) -> bool:
    alt = str(tag.get("alt", "") or "")
    src = str(tag.get("src", "") or "")
    return bool(_LATEX_PATTERN.search(alt) or "latex" in src.lower() or "mathjax" in src.lower())


def _is_placeholder(tag: Tag) -> bool:
    src = str(tag.get("src", "") or "")
    return bool(_BASE64_PATTERN.match(src) or _PLACEHOLDER_SVG.match(src))


def promote_lazy_images(soup: BeautifulSoup) -> None:
    for img in soup.find_all("img"):
        if not isinstance(img, Tag):
            continue
        for data_attr in ["data-src", "data-lazy-src", "data-original"]:
            val = img.get(data_attr)
            if val and isinstance(val, str) and not img.get("src"):
                img["src"] = val
        for data_attr in ["data-srcset", "data-lazy-srcset"]:
            val = img.get(data_attr)
            if val and isinstance(val, str) and not img.get("srcset"):
                img["srcset"] = val


def remove_small_images(soup: BeautifulSoup) -> None:
    for img in soup.find_all("img"):
        if not isinstance(img, Tag):
            continue
        if _is_math_image(img) or _is_placeholder(img):
            continue
        if _is_too_small(img):
            img.decompose()


def process_pictures(soup: BeautifulSoup) -> None:
    for picture in soup.find_all("picture"):
        if not isinstance(picture, Tag):
            continue
        img = picture.find("img")
        if img and isinstance(img, Tag):
            # Select highest-res source from srcset if available
            best_src = None
            for source in picture.find_all("source"):
                if not isinstance(source, Tag):
                    continue
                srcset = str(source.get("srcset", "") or "")
                if srcset:
                    parts = [s.strip().split() for s in srcset.split(",") if s.strip()]
                    for part in reversed(parts):
                        if part:
                            candidate = part[0]
                            if candidate and not _BASE64_PATTERN.match(candidate):
                                best_src = candidate
                                break
                if best_src:
                    break
            if best_src:
                img["src"] = best_src
            picture.replace_with(img.extract())


def process_images(soup: BeautifulSoup, remove_small: bool = True) -> None:
    promote_lazy_images(soup)
    process_pictures(soup)
    if remove_small:
        remove_small_images(soup)
