import re

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

from pydefuddle.constants import ALLOWED_ATTRIBUTES, TRAILING_CONTENT_PATTERNS


def remove_comments(soup: BeautifulSoup) -> None:
    for comment in soup.find_all(string=lambda t: isinstance(t, Comment)):
        comment.extract()


def normalize_headings(soup: BeautifulSoup) -> None:
    # Demote h1 → h2 to avoid duplicate top-level headings
    h1_tags = soup.find_all("h1")
    if len(h1_tags) > 1:
        for h1 in h1_tags[1:]:
            h1.name = "h2"


def normalize_whitespace(soup: BeautifulSoup) -> None:
    for tag in soup.find_all(string=True):
        if isinstance(tag, NavigableString) and not isinstance(tag, Comment):
            new = re.sub(r"[^\S\n]+", " ", str(tag))
            new = re.sub(r"​|­|﻿", "", new)  # zero-width chars
            if new != str(tag):
                tag.replace_with(new)


def remove_empty_elements(soup: BeautifulSoup) -> None:
    removable = {"p", "div", "span", "section", "aside", "li", "dt", "dd"}
    changed = True
    while changed:
        changed = False
        for tag in soup.find_all(removable):
            if not isinstance(tag, Tag):
                continue
            if not tag.get_text(strip=True) and not tag.find(["img", "video", "audio", "iframe", "svg", "picture"]):
                tag.decompose()
                changed = True


def strip_attributes(soup: BeautifulSoup) -> None:
    for tag in soup.find_all(True):
        if not isinstance(tag, Tag):
            continue
        attrs_to_remove = [k for k in tag.attrs if k not in ALLOWED_ATTRIBUTES]
        for attr in attrs_to_remove:
            del tag.attrs[attr]


def unwrap_single_cell_tables(soup: BeautifulSoup) -> None:
    for table in soup.find_all("table"):
        if not isinstance(table, Tag):
            continue
        rows = table.find_all("tr")
        cells = table.find_all(["td", "th"])
        if len(rows) == 1 and len(cells) == 1:
            cell = cells[0]
            if isinstance(cell, Tag):
                table.replace_with(cell)


def convert_role_paragraphs(soup: BeautifulSoup) -> None:
    for tag in soup.find_all(attrs={"role": "paragraph"}):
        if isinstance(tag, Tag):
            tag.name = "p"


def collapse_consecutive_brs(soup: BeautifulSoup) -> None:
    for tag in soup.find_all("br"):
        if not isinstance(tag, Tag):
            continue
        next_sib = tag.next_sibling
        while next_sib and isinstance(next_sib, NavigableString) and not next_sib.strip():
            next_sib = next_sib.next_sibling
        if next_sib and isinstance(next_sib, Tag) and next_sib.name == "br":
            tag.decompose()


def unwrap_divs(soup: BeautifulSoup) -> None:
    changed = True
    while changed:
        changed = False
        for div in soup.find_all("div"):
            if not isinstance(div, Tag):
                continue
            children = [c for c in div.children if not (isinstance(c, NavigableString) and not c.strip())]
            if len(children) == 1 and isinstance(children[0], Tag):
                if children[0].name not in {"table", "pre", "ul", "ol", "blockquote"}:
                    div.replace_with(children[0])
                    changed = True


def remove_trailing_boilerplate(soup: BeautifulSoup) -> None:
    body = soup.body or soup
    # Walk backwards through top-level children and remove boilerplate
    children = list(body.children)
    for child in reversed(children):
        if not isinstance(child, Tag):
            continue
        text = child.get_text(strip=True)
        if not text:
            continue
        if any(p.match(text) for p in TRAILING_CONTENT_PATTERNS):
            child.decompose()
        else:
            break


def standardize(soup: BeautifulSoup) -> None:
    remove_comments(soup)
    convert_role_paragraphs(soup)
    normalize_headings(soup)
    unwrap_single_cell_tables(soup)
    collapse_consecutive_brs(soup)
    strip_attributes(soup)
    normalize_whitespace(soup)
    remove_empty_elements(soup)
    unwrap_divs(soup)
    remove_trailing_boilerplate(soup)
