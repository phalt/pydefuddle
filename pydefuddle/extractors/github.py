"""Port of upstream ``src/extractors/github.ts``: issues and pull requests."""

from typing import Any

from pydefuddle._date import parse_date, to_iso_string
from pydefuddle._js import js_re, slice_utf16, trim
from pydefuddle.dom import Document, Element
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.extractors._comments import CommentData, build_comment_tree, build_content_html
from pydefuddle.utils.dom import parse_html

_IS_ISSUE = js_re(r"/\/issues\/\d+/")
_IS_PR = js_re(r"/\/pull\/\d+/")
_REPO_IN_URL = js_re(r"/github\.com\/([^\/]+)\/([^\/]+)/")
_REPO_IN_TITLE = js_re(r"/([^\/\s]+)\/([^\/\s]+)/")
_HIGHLIGHT_LANGUAGE = js_re(r"/highlight-source-(\w+)/")
_USER_IN_HREF = js_re(r"/github\.com\/([^\/\?#]+)/")
_SPACES = js_re(r"/\s+/g")

_SITE_SELECTORS = [
    'meta[name="expected-hostname"][content="github.com"]',
    'meta[name="octolytics-url"]',
    'meta[name="github-keyboard-shortcuts"]',
    ".js-header-wrapper",
    "#js-repo-pjax-container",
]
_ISSUE_SELECTORS = ['[data-testid="issue-metadata-sticky"]', '[data-testid="issue-title"]']
_PR_SELECTORS = [".pull-discussion-timeline", ".discussion-timeline", ".gh-header-title", ".js-issue-title"]
_ISSUE_AUTHOR_SELECTORS = [
    'a[data-testid="issue-body-header-author"]',
    ".IssueBodyHeaderAuthor-module__authorLoginLink--_S7aT",
    ".ActivityHeader-module__AuthorLink--iofTU",
    'a[href*="/users/"][data-hovercard-url*="/users/"]',
    'a[aria-label*="profile"]',
]
_COMMENT_AUTHOR_SELECTORS = [
    ".ActivityHeader-module__AuthorLink--iofTU",
    'a[data-testid="avatar-link"]',
    'a[href^="/"][data-hovercard-url*="/users/"]',
]


def _attr(el: Element | None, name: str) -> str:
    return (el.get_attribute(name) or "") if el is not None else ""


def _iso_date(timestamp: str) -> str:
    """``new Date(timestamp).toISOString().split('T')[0]``, for a non-empty timestamp."""
    date = parse_date(timestamp)
    if date is None:
        raise ValueError(f"Invalid time value: {timestamp}")
    return to_iso_string(date).split("T")[0]


class GitHubExtractor(BaseExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self.is_issue = _IS_ISSUE.test(url)
        self.is_pr = _IS_PR.test(url)

    def can_extract(self) -> bool:
        if not any(self.document.query_selector(selector) is not None for selector in _SITE_SELECTORS):
            return False
        if self.is_issue:
            return any(self.document.query_selector(selector) is not None for selector in _ISSUE_SELECTORS)
        if self.is_pr:
            return any(self.document.query_selector(selector) is not None for selector in _PR_SELECTORS)
        return False

    def extract(self) -> ExtractorResult:
        owner, repo = self._repo_info()
        pr_body = self._pr_body() if self.is_pr else None
        post_content, author, published = self._pr_content(pr_body) if self.is_pr else self._issue_content()
        comments = ""
        if self.options.include_replies is not False:
            comments = self._pr_comments(pr_body) if self.is_pr else self._comments()
        content_html = build_content_html("github", post_content, comments)
        return ExtractorResult(
            content_html=content_html,
            variables={
                "title": self.document.title,
                "author": author,
                "published": published,
                "site": f"GitHub - {owner}/{repo}",
                "description": self._description(content_html),
            },
        )

    def _issue_content(self) -> tuple[str, str, str]:
        container = self.document.query_selector('[data-testid="issue-viewer-issue-container"]')
        if container is None:
            return "", "", ""
        author = _author(container, _ISSUE_AUTHOR_SELECTORS)
        published = _attr(container.query_selector("relative-time"), "datetime")
        body = container.query_selector('[data-testid="issue-body-viewer"] .markdown-body')
        return (self._clean_body(body) if body is not None else "", author, published)

    def _comments(self) -> str:
        comments: list[CommentData] = []
        seen: set[str] = set()
        for element in self.document.query_selector_all("[data-wrapper-timeline-id]"):
            container = element.query_selector(".react-issue-comment")
            if container is None:
                continue
            comment_id = element.get_attribute("data-wrapper-timeline-id")
            if not comment_id or comment_id in seen:
                continue
            seen.add(comment_id)

            timestamp = _attr(container.query_selector("relative-time"), "datetime")
            body = container.query_selector(".markdown-body")
            if body is None:
                continue
            content = self._clean_body(body)
            if not content:
                continue
            comments.append(
                CommentData(
                    author=_author(container, _COMMENT_AUTHOR_SELECTORS),
                    date=_iso_date(timestamp) if timestamp else "",
                    content=content,
                )
            )
        return build_comment_tree(comments)

    def _pr_body(self) -> Element | None:
        return self.document.query_selector('[id^="pullrequest-"]') or self.document.query_selector(".timeline-comment")

    def _pr_content(self, pr_body: Element | None) -> tuple[str, str, str]:
        body = (pr_body.query_selector(".comment-body.markdown-body") if pr_body is not None else None) or (
            self.document.query_selector(".comment-body.markdown-body")
        )
        author = (pr_body.query_selector(".author") if pr_body is not None else None) or (
            self.document.query_selector(".gh-header-meta .author")
        )
        published = _attr(pr_body.query_selector("relative-time") if pr_body is not None else None, "datetime")
        return (
            self._clean_body(body) if body is not None else "",
            trim(author.text_content) if author is not None else "",
            published,
        )

    def _pr_comments(self, pr_body: Element | None) -> str:
        comments: list[CommentData] = []
        # Regular comments and code review comments.
        for comment in self.document.query_selector_all(".timeline-comment, .review-comment"):
            if pr_body is not None and (comment is pr_body or pr_body.contains(comment)):
                continue
            author = comment.query_selector(".author")
            timestamp = _attr(comment.query_selector("relative-time"), "datetime")
            body = comment.query_selector(".comment-body.markdown-body")
            if body is None:
                continue
            content = self._clean_body(body)
            if not content:
                continue
            comments.append(
                CommentData(
                    author=trim(author.text_content) if author is not None else "",
                    date=_iso_date(timestamp) if timestamp else "",
                    content=content,
                )
            )
        return build_comment_tree(comments)

    def _clean_body(self, body: Element) -> str:
        clean = body.clone_node(True)
        assert isinstance(clean, Element)
        for el in clean.query_selector_all('button, [data-testid*="button"], [data-testid*="menu"]'):
            el.remove()
        for el in clean.query_selector_all(".js-clipboard-copy, .zeroclipboard-container"):
            el.remove()

        # GitHub writes a highlighted block as <div class="highlight highlight-source-x"><pre>spans</pre></div>.
        # The <pre> has no <code> child, which breaks the Markdown conversion.
        for pre in clean.query_selector_all('div.highlight[class*="highlight-source-"] pre, div.highlight pre'):
            wrapper = pre.parent_element
            if wrapper is None:
                continue
            language = _HIGHLIGHT_LANGUAGE.match(wrapper.class_name)
            content = wrapper.get_attribute("data-snippet-clipboard-copy-content") or pre.text_content
            code = self.document.create_element("code")
            if language:
                code.set_attribute("class", f"language-{language[1]}")
                code.set_attribute("data-lang", language[1])
            code.text_content = content
            new_pre = self.document.create_element("pre")
            new_pre.append_child(code)
            wrapper.replace_with(new_pre)

        return trim(clean.inner_html)

    def _repo_info(self) -> tuple[str, str]:
        if m := _REPO_IN_URL.match(self.url):
            return m[1], m[2]
        m = _REPO_IN_TITLE.match(self.document.title)
        return (m[1], m[2]) if m else ("", "")

    def _description(self, content: str) -> str:
        if not content:
            return ""
        container = self.document.create_element("div")
        container.append_child(parse_html(self.document, content))
        return _SPACES.replace(slice_utf16(trim(container.text_content), 140), " ")


def _author(container: Element, selectors: list[str]) -> str:
    for selector in selectors:
        link = container.query_selector(selector)
        if link is None:
            continue
        href = link.get_attribute("href")
        if not href:
            continue
        if href.startswith("/"):
            return href[1:]
        if "github.com/" in href:
            if (m := _USER_IN_HREF.match(href)) and m[1]:
                return m[1]
    return "Unknown"
