"""Port of upstream ``src/extractors/threads.ts``."""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from pydefuddle._date import iso_day
from pydefuddle._js import decode_uri_component, js_re, parse_int, slice_utf16, trim
from pydefuddle._url import InvalidURL, parse_url
from pydefuddle.dom import Document, Element
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.extractors._comments import CommentData, build_comment_tree, build_content_html, build_quoted_post
from pydefuddle.utils.dom import escape_html

_SKIPPED_TEXT = ("Author", "·", "Top", "View activity")
_SHORT_DATE = js_re(r"/^\d{2}\/\d{2}\/\d{2}$/")
_POST_PATH = js_re(r"/^@?\w+\/post\/\w+$/")
_THREAD_NUMBER = js_re(r"/\s*\d+\s*\/\s*\d+\s*$/")
_FRACTION = js_re(r"/^\d+\/\d+$/")
_USERNAME_PATH = js_re(r"/\/@([^/]+)/")
_POST_PERMALINK = js_re(r"/\/@[\w.]+\/post\//")
_QUOTED_PATH = js_re(r"/\/@([^/]+)\/post\//")
_COMMENTS = js_re(r"/<!--.*?-->/g")
_SPACES = js_re(r"/\s+/g")
_TEXT_FRAGMENTS = js_re(r'/"text_fragments"/g')


def _member(obj: Any, key: str) -> Any:
    """``obj[key]`` as JavaScript reads it, which is undefined for anything but an object."""
    return obj.get(key) if isinstance(obj, dict) else None


def _values(obj: dict[str, Any] | list[Any]) -> Iterator[Any]:
    """The values to walk: array indices in order, then the other keys as inserted, minus the quoted post."""
    if isinstance(obj, list):
        yield from obj
        return
    index = [k for k in obj if k.isascii() and k.isdigit()]
    for key in sorted(index, key=int) + [k for k in obj if k not in index]:
        if key != "quoted_post":
            yield obj[key]


def _reject_constant(name: str) -> Any:
    """``JSON.parse`` has no NaN or Infinity."""
    raise ValueError(name)


def _fragment_text(fragment: Any) -> str:
    plaintext = _member(fragment, "plaintext")
    if plaintext:
        return str(plaintext)
    username = _member(_member(fragment, "mention_fragment"), "username")
    if username:
        return f"@{username}"
    return str(_member(fragment, "linkified_web_url") or "")


@dataclass
class _Post:
    username: str
    date: str
    permalink: str
    # HTML
    content: str
    element: Element


class ThreadsExtractor(BaseExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        all_pagelets = document.query_selector_all('[data-pagelet^="threads_post_page_"]')
        self.pagelets = [p for p in all_pagelets if p.query_selector('a[href^="/@"], time[datetime]') is not None]

        # Server-rendered HTML has no pagelets, only a region with /@username links.
        self.region_container: Element | None = None
        if not self.pagelets:
            region = document.query_selector('div[role="region"]')
            if region is not None and region.query_selector('a[href^="/@"]') is not None:
                self.region_container = region

    def can_extract(self) -> bool:
        return bool(self.pagelets) or self.region_container is not None

    def extract(self) -> ExtractorResult:
        if not self.pagelets and self.region_container is not None:
            return self._extract_from_region(self.region_container)

        main_author = self._username(self.pagelets[0])

        thread_posts: list[_Post] = []
        reply_posts: list[list[_Post]] = []
        thread_ended = False
        for pagelet in self.pagelets:
            posts = self._posts_from_pagelet(pagelet)
            if not posts:
                continue
            if not thread_ended and posts[0].username == main_author and len(posts) == 1:
                thread_posts.append(posts[0])
            else:
                thread_ended = True
                reply_posts.append(posts)

        post_content = "\n<hr>\n".join(post.content for post in thread_posts)
        comments = self._extract_comments(reply_posts) if self.options.include_replies is not False else ""

        author = f"@{main_author}"
        variables = {
            "title": self.post_title(author, "Threads"),
            "author": author,
            "site": "Threads",
            "description": self._description(thread_posts[0].element if thread_posts else None),
        }
        published = thread_posts[0].date if thread_posts else ""
        if published:
            variables["published"] = published
        return ExtractorResult(content_html=build_content_html("threads", post_content, comments), variables=variables)

    def _extract_from_region(self, region: Element) -> ExtractorResult:
        """Extract server-rendered HTML, where the post has no pagelet wrapper."""
        main_author = self._username(region)
        if not main_author:
            return ExtractorResult()
        author = f"@{main_author}"

        post_content = self._post_content(region)
        comments = self._comments_from_json(main_author) if self.options.include_replies is not False else ""

        variables = {
            "title": self.post_title(author, "Threads"),
            "author": author,
            "site": "Threads",
            "description": self._description(region),
        }
        date = self._date(region)
        if date:
            variables["published"] = date
        return ExtractorResult(content_html=build_content_html("threads", post_content, comments), variables=variables)

    def _comments_from_json(self, main_author: str) -> str:
        """Read the replies out of the React hydration JSON, which can span several scripts."""
        posts: list[tuple[str, str]] = []
        seen = set()
        for script in self.document.query_selector_all('script[type="application/json"]'):
            raw = script.text_content
            if len(_TEXT_FRAGMENTS.match_all(raw)) < 2 or '"username"' not in raw:
                continue
            try:
                data = json.loads(raw, parse_constant=_reject_constant)
                for username, text in self._posts_in_json(data, 0, []):
                    key = f"{username}:{slice_utf16(text, 80)}"
                    if key in seen:
                        continue
                    seen.add(key)
                    posts.append((username, text))
            except Exception:
                continue

        if len(posts) < 2:
            return ""

        # The first entry by the main author is the post itself.
        comments = []
        first_by_main_author = True
        for username, text in posts:
            if first_by_main_author and username == main_author:
                first_by_main_author = False
                continue
            comments.append(CommentData(author=f"@{username}", date="", content=f"<p>{escape_html(text)}</p>"))
        return build_comment_tree(comments) if comments else ""

    def _posts_in_json(self, obj: Any, depth: int, results: list[tuple[str, str]]) -> list[tuple[str, str]]:
        if depth > 35 or not isinstance(obj, (dict, list)):
            return results

        username = _member(_member(obj, "user"), "username")
        if username and isinstance(username, str):
            text = self._text_from_json(obj, 0)
            if text:
                results.append((username, text))

        for value in _values(obj):
            self._posts_in_json(value, depth + 1, results)
        return results

    def _text_from_json(self, obj: Any, depth: int) -> str | None:
        if depth > 10 or not isinstance(obj, (dict, list)):
            return None
        fragments = _member(_member(obj, "text_fragments"), "fragments")
        if isinstance(fragments, list):
            return "".join(_fragment_text(fragment) for fragment in fragments)
        for value in _values(obj):
            result = self._text_from_json(value, depth + 1)
            if result:
                return result
        return None

    def _posts_from_pagelet(self, pagelet: Element) -> list[_Post]:
        posts = []
        for container in pagelet.query_selector_all("[data-pressable-container]"):
            # A pressable inside another pressable is a quoted post.
            parent = container.parent_element
            if parent is not None and parent.closest("[data-pressable-container]") is not None:
                continue
            username = self._username(container)
            if not username:
                continue
            posts.append(
                _Post(
                    username=username,
                    date=self._date(container),
                    permalink=self._permalink(container),
                    content=self._post_content(container),
                    element=container,
                )
            )
        return posts

    def _extract_comments(self, reply_posts: list[list[_Post]]) -> str:
        comments = []
        for posts in reply_posts:
            # One post is a top-level reply, several are a linear reply chain.
            for i, post in enumerate(posts):
                depth = 0 if len(posts) == 1 else i
                comments.append(
                    CommentData(
                        author=f"@{post.username}",
                        date=post.date,
                        content=post.content,
                        depth=depth,
                        url=post.permalink,
                    )
                )
        return build_comment_tree(comments) if comments else ""

    def _username(self, container: Element) -> str:
        for link in container.query_selector_all('a[href^="/@"][role="link"]'):
            text = trim(link.text_content)
            if text and "profile picture" not in text:
                return text

        first_link = container.query_selector('a[href^="/@"]')
        if first_link is not None:
            match = _USERNAME_PATH.match(first_link.get_attribute("href") or "")
            return match[1] if match else ""
        return ""

    def _date(self, container: Element) -> str:
        time_el = container.query_selector("time[datetime]")
        return iso_day(time_el.get_attribute("datetime") or "") if time_el is not None else ""

    def _permalink(self, container: Element) -> str:
        time_link = container.query_selector('a[href*="/post/"]')
        if time_link is None:
            return ""
        href = time_link.get_attribute("href") or ""
        return href if href.startswith("http") else f"https://www.threads.com{href}"

    def _post_content(self, container: Element) -> str:
        parts = []
        for span in container.query_selector_all('span[dir="auto"]'):
            if span.closest('a[href^="/@"], a[href*="/post/"], a[href*="l.threads.com"], time') is not None:
                continue
            if span.closest('[role="button"]') is not None:
                continue
            text = trim(span.text_content)
            if not text or text in _SKIPPED_TEXT:
                continue
            if _SHORT_DATE.test(text) or _POST_PATH.test(text):
                continue
            if not _strip_thread_number(text):
                continue
            cleaned_html = self._clean_text(span)
            if cleaned_html:
                parts.append(f"<p>{cleaned_html}</p>")

        extras = (
            self._extract_images(container),
            self._extract_link_card(container),
            self._extract_quoted_post(container),
        )
        parts += [extra for extra in extras if extra]
        return "\n".join(parts)

    def _clean_text(self, span: Element) -> str:
        clone = span.clone_node(True)
        assert isinstance(clone, Element)
        document = clone.owner_document
        assert document is not None
        _remove_thread_numbers(clone)

        for link in clone.query_selector_all("a"):
            href = link.get_attribute("href") or ""
            text = trim(link.text_content)
            if _POST_PERMALINK.match(href):
                link.remove()
                continue

            clean_link = document.create_element("a")
            if "l.threads.com" in href:
                clean_link.set_attribute("href", self._unwrap_redirect_url(href))
            elif href.startswith("/@"):
                username = href[2:]
                clean_link.set_attribute("href", f"https://www.threads.com/@{username}")
                clean_link.text_content = f"@{username}"
                link.replace_with(clean_link)
                continue
            else:
                clean_link.set_attribute("href", href if href.startswith("http") else f"https://www.threads.com{href}")
            clean_link.text_content = text
            link.replace_with(clean_link)

        for el in clone.query_selector_all("span, div"):
            el.replace_with(*el.child_nodes)

        html = trim(clone.inner_html or clone.text_content)
        html = _COMMENTS.replace(html, "")
        return trim(_SPACES.replace(html, " "))

    def _unwrap_redirect_url(self, href: str) -> str:
        try:
            actual = parse_url(href).search_param("u")
            return decode_uri_component(actual) if actual else href
        except (InvalidURL, ValueError):
            return href

    def _extract_images(self, container: Element) -> str:
        images = []
        for img in container.query_selector_all("img"):
            alt = img.get_attribute("alt") or ""
            src = img.get_attribute("src") or ""
            if "profile picture" in alt or not src:
                continue
            if img.closest('a[href*="l.threads.com"]') is not None:
                continue
            width = parse_int(img.get_attribute("width") or "0") or 0
            if 0 < width <= 48:
                continue
            images.append(f'<img src="{escape_html(src)}" alt="{escape_html(alt)}" />')
        return "\n".join(images)

    def _extract_link_card(self, container: Element) -> str:
        for card_link in container.query_selector_all('a[href*="l.threads.com"]'):
            img = card_link.query_selector("img")
            if img is None:
                continue
            actual_url = self._unwrap_redirect_url(card_link.get_attribute("href") or "")
            img_src = img.get_attribute("src") or ""
            img_alt = img.get_attribute("alt") or ""
            if img_src:
                return (
                    f'<a href="{escape_html(actual_url)}">'
                    f'<img src="{escape_html(img_src)}" alt="{escape_html(img_alt)}" /></a>'
                )
        return ""

    def _extract_quoted_post(self, container: Element) -> str:
        # In a browser the quoted post is a nested pressable container.
        nested = container.query_selector("[data-pressable-container]")
        if nested is not None:
            return self._quoted_post_from(nested)

        # In server HTML it is the second /@user/post/ link, the one with text of its own.
        for link in container.query_selector_all('a[href*="/post/"]'):
            text = trim(link.text_content)
            if _SHORT_DATE.test(text):
                continue
            href = link.get_attribute("href") or ""
            match = _QUOTED_PATH.match(href)
            if not match:
                continue
            return build_quoted_post(
                content=f"<p>{escape_html(text)}</p>",
                author=f"@{match[1]}",
                url=href if href.startswith("http") else f"https://www.threads.com{href}",
            )
        return ""

    def _quoted_post_from(self, quoted_container: Element) -> str:
        username = self._username(quoted_container)
        date = self._date(quoted_container)

        # The text of a quoted post often sits inside its permalink, so only skip @-links.
        content = ""
        for span in quoted_container.query_selector_all('span[dir="auto"]'):
            if span.closest('[role="button"], time') is not None:
                continue
            link = span.closest('a[href^="/@"]')
            if link is not None and "/post/" not in (link.get_attribute("href") or ""):
                continue
            text = trim(span.text_content)
            if not text or text in ("·", "Author"):
                continue
            if _SHORT_DATE.test(text):
                continue
            cleaned = _strip_thread_number(text)
            if cleaned:
                content += f"<p>{escape_html(cleaned)}</p>\n"

        return build_quoted_post(content=trim(content), author=f"@{username}" if username else "", date=date)

    def _description(self, container: Element | None) -> str:
        if container is None:
            return ""
        for span in container.query_selector_all('span[dir="auto"]'):
            if span.closest('a[href^="/@"], [role="button"], a[href*="/post/"], time') is not None:
                continue
            text = trim(span.text_content)
            if not text or text in _SKIPPED_TEXT:
                continue
            if _SHORT_DATE.test(text):
                continue
            cleaned = _strip_thread_number(text)
            if cleaned:
                return _SPACES.replace(slice_utf16(cleaned, 140), " ")
        return ""


def _strip_thread_number(text: str) -> str:
    return trim(_THREAD_NUMBER.replace(text, ""))


def _remove_thread_numbers(container: Element) -> None:
    """A thread number is a div whose whole text is a fraction such as ``1/2``, split across spans."""
    for div in container.query_selector_all("div"):
        text = trim(div.text_content)
        if _FRACTION.test(text) and len(div.query_selector_all("span")) >= 2:
            div.remove()
