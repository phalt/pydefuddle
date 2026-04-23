import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Tag


def _meta(soup: BeautifulSoup, *names: str) -> str:
    for name in names:
        tag = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
        if tag and isinstance(tag, Tag):
            val = tag.get("content", "")
            if val and isinstance(val, str):
                return val.strip()
    return ""


def _schema_prop(schema: dict, *keys: str) -> str:
    for key in keys:
        val = schema.get(key, "")
        if isinstance(val, list):
            val = val[0] if val else ""
        if isinstance(val, dict):
            val = val.get("name", "") or val.get("@value", "")
        if val and isinstance(val, str):
            return val.strip()
    return ""


def _extract_schema(soup: BeautifulSoup) -> dict:
    for tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            import json

            data = json.loads(tag.string or "")
            if isinstance(data, list):
                data = data[0]
            if isinstance(data, dict):
                return data
        except Exception:
            continue
    return {}


def extract_title(soup: BeautifulSoup, schema: dict) -> str:
    candidates = [
        _meta(soup, "og:title", "twitter:title"),
        _schema_prop(schema, "headline", "name"),
    ]
    tag_title = soup.find("title")
    if tag_title:
        candidates.append(tag_title.get_text(strip=True))
    h1 = soup.find("h1")
    if h1 and isinstance(h1, Tag):
        candidates.append(h1.get_text(strip=True))

    for c in candidates:
        if c:
            # Strip site name suffix patterns: "Title | Site" or "Title - Site" or "Title – Site"
            cleaned = re.split(r"\s*[|\-–—]\s*", c)[0].strip()
            if cleaned:
                return cleaned
    return ""


def extract_author(soup: BeautifulSoup, schema: dict) -> str:
    # Meta tags
    val = _meta(soup, "author", "article:author", "dc.creator", "citation_author", "twitter:creator")
    if val:
        return val

    # Schema.org
    val = _schema_prop(schema, "author")
    if val:
        return val

    # DOM elements
    for sel in ["[rel='author']", ".author", "[class*='author']", "[itemprop='author']"]:
        el = soup.select_one(sel)
        if el and isinstance(el, Tag):
            text = el.get_text(strip=True)
            if text and len(text) < 100:
                return text

    # "By ..." patterns near the top of the document
    for el in soup.find_all(["p", "span", "div"], limit=30):
        if isinstance(el, Tag):
            text = el.get_text(strip=True)
            m = re.match(r"^[Bb]y\s+([A-Z][^,\n]{2,60})", text)
            if m:
                return m.group(1).strip()

    return ""


def extract_published(soup: BeautifulSoup, schema: dict) -> str:
    val = _meta(
        soup,
        "article:published_time",
        "datePublished",
        "date",
        "pubdate",
        "DC.date",
        "citation_date",
        "og:article:published_time",
    )
    if val:
        return val

    val = _schema_prop(schema, "datePublished", "dateCreated")
    if val:
        return val

    for el in soup.find_all(["time"], limit=5):
        if isinstance(el, Tag):
            dt = el.get("datetime", "")
            if dt and isinstance(dt, str):
                return dt
            text = el.get_text(strip=True)
            if text:
                return text

    return ""


def extract_description(soup: BeautifulSoup, schema: dict) -> str:
    val = _meta(soup, "og:description", "twitter:description", "description")
    if val:
        return val
    return _schema_prop(schema, "description", "abstract")


def extract_image(soup: BeautifulSoup, schema: dict) -> str:
    val = _meta(soup, "og:image", "twitter:image", "twitter:image:src")
    if val:
        return val
    return _schema_prop(schema, "image", "thumbnailUrl")


def extract_favicon(soup: BeautifulSoup, base_url: str = "") -> str:
    for rel in ["shortcut icon", "icon", "apple-touch-icon"]:
        tag = soup.find("link", attrs={"rel": lambda r: r and rel in (r if isinstance(r, list) else [r])})
        if tag and isinstance(tag, Tag):
            href = tag.get("href", "")
            if href and isinstance(href, str):
                if href.startswith("http"):
                    return href
                if base_url:
                    parsed = urlparse(base_url)
                    return f"{parsed.scheme}://{parsed.netloc}{href}"
                return href
    return ""


def extract_domain(soup: BeautifulSoup, url: str = "") -> str:
    if url:
        return urlparse(url).netloc
    canonical = soup.find("link", attrs={"rel": "canonical"})
    if canonical and isinstance(canonical, Tag):
        href = canonical.get("href", "")
        if href and isinstance(href, str):
            return urlparse(href).netloc
    og_url = _meta(soup, "og:url")
    if og_url:
        return urlparse(og_url).netloc
    return ""


def extract_site_title(soup: BeautifulSoup, schema: dict) -> str:
    val = _meta(soup, "og:site_name")
    if val:
        return val
    return _schema_prop(schema, "publisher", "isPartOf")


def extract_language(soup: BeautifulSoup, schema: dict) -> str:
    html_tag = soup.find("html")
    if html_tag and isinstance(html_tag, Tag):
        lang = html_tag.get("lang", "")
        if lang and isinstance(lang, str):
            return lang
    val = _meta(soup, "content-language", "language")
    if val:
        return val
    return _schema_prop(schema, "inLanguage")


def extract_all(soup: BeautifulSoup, url: str = "") -> dict:
    schema = _extract_schema(soup)
    return {
        "title": extract_title(soup, schema),
        "author": extract_author(soup, schema),
        "published": extract_published(soup, schema),
        "description": extract_description(soup, schema),
        "image": extract_image(soup, schema),
        "favicon": extract_favicon(soup, url),
        "domain": extract_domain(soup, url),
        "site_title": extract_site_title(soup, schema),
        "language": extract_language(soup, schema),
    }
