"""Port of upstream ``src/extractors/x-article.ts``."""

from typing import Any

from pydefuddle._js import from_utf16, js_re, slice_utf16, trim
from pydefuddle.dom import Document, Element, Node, Text
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.utils.dom import escape_html

ARTICLE_READ_VIEW = '[data-testid="twitterArticleReadView"]'
ARTICLE_CONTAINER = '[data-testid="twitterArticleRichTextView"]'
TITLE = '[data-testid="twitter-article-title"]'
AUTHOR = '[itemprop="author"]'
AUTHOR_NAME = 'meta[itemprop="name"]'
AUTHOR_HANDLE = 'meta[itemprop="additionalName"]'
IMAGES = '[data-testid="tweetPhoto"] img'
DRAFT_PARAGRAPHS = ".longform-unstyled, .public-DraftStyleDefault-block"
BOLD_SPANS = 'span[style*="font-weight: bold"]'
DRAFT_ATTRIBUTES = "[data-offset-key]"
EMBEDDED_TWEET = '[data-testid="simpleTweet"]'
TWEET_TEXT = '[data-testid="tweetText"]'
USER_NAME = '[data-testid="User-Name"]'
CODE_BLOCK = '[data-testid="markdown-code-block"]'

_AUTHOR_IN_URL = js_re(r"/\/([a-zA-Z0-9_][a-zA-Z0-9_]{0,14})\/(article|status)\/\d+/")
_AUTHOR_IN_OG_TITLE = js_re(r"/^(?:\(\d+\)\s+)?(.+?)\s+on\s+X\s*:/")
_LANGUAGE_CLASS = js_re(r"/language-(\w+)/")
_IMAGE_NAME = js_re(r"/&name=\w+/")
_SPACES = js_re(r"/\s+/g")


class XArticleExtractor(BaseExtractor):
    def __init__(
        self, document: Document, url: str, schema_org_data: Any = None, options: ExtractorOptions | None = None
    ):
        super().__init__(document, url, schema_org_data, options)
        self.article_container = document.query_selector(ARTICLE_CONTAINER)

    def can_extract(self) -> bool:
        return self.article_container is not None

    def extract(self) -> ExtractorResult:
        return ExtractorResult(
            content_html=self._extract_content(),
            variables={
                "title": self._extract_title(),
                "author": self._extract_author(),
                "site": "X (Twitter)",
                "description": self._create_description(),
            },
        )

    def _extract_title(self) -> str:
        title_el = self.document.query_selector(TITLE)
        return (trim(title_el.text_content) if title_el is not None else "") or "Untitled X Article"

    def _extract_author(self) -> str:
        container = self.document.query_selector(AUTHOR)
        if container is None:
            return self._author_from_url()
        name_el = container.query_selector(AUTHOR_NAME)
        handle_el = container.query_selector(AUTHOR_HANDLE)
        name = name_el.get_attribute("content") if name_el is not None else None
        handle = handle_el.get_attribute("content") if handle_el is not None else None
        if name and handle:
            return f"{name} (@{handle})"
        return name or handle or self._author_from_url()

    def _author_from_url(self) -> str:
        """The username before ``/article/`` or ``/status/``, leaving out system paths such as ``/i/``."""
        match = _AUTHOR_IN_URL.match(self.url)
        return f"@{match[1]}" if match else self._author_from_og_title()

    def _author_from_og_title(self) -> str:
        meta = self.document.query_selector('meta[property="og:title"]')
        og_title = (meta.get_attribute("content") or "") if meta is not None else ""
        # Titles read "(4) Example Name on X: ..." or "Example Name on X: ...".
        match = _AUTHOR_IN_OG_TITLE.match(og_title)
        return trim(match[1]) if match else "Unknown"

    def _extract_content(self) -> str:
        if self.article_container is None:
            return ""
        clone = self.article_container.clone_node(True)
        assert isinstance(clone, Element)
        self._clean_content(clone)
        return f'<article class="x-article">{self._extract_header_image()}{clone.inner_html}</article>'

    def _extract_header_image(self) -> str:
        read_view = self.document.query_selector(ARTICLE_READ_VIEW)
        if read_view is None:
            return ""
        header_photo = read_view.query_selector(IMAGES)
        if header_photo is None:
            return ""
        assert self.article_container is not None
        if self.article_container.contains(header_photo):
            return ""
        src = header_photo.get_attribute("src")
        if not src:
            return ""
        alt = trim(_SPACES.replace(header_photo.get_attribute("alt") or "", " ")) or "Image"
        return f'<img src="{escape_html(self._upgrade_image_src(src))}" alt="{escape_html(alt)}">'

    def _clean_content(self, container: Element) -> None:
        document = container.owner_document or self.document

        # The complex elements go first, before the other changes.
        self._convert_embedded_tweets(container, document)
        self._convert_code_blocks(container, document)
        self._convert_headers(container, document)
        self._unwrap_linked_images(container, document)
        self._upgrade_image_quality(container)
        # Bold spans go before the paragraphs, so that the formatting survives.
        self._convert_bold_spans(container, document)
        self._convert_draft_paragraphs(container, document)
        self._remove_draft_attributes(container)
        self._repair_surrogate_pairs(container)

    def _convert_embedded_tweets(self, container: Element, document: Document) -> None:
        for tweet in container.query_selector_all(EMBEDDED_TWEET):
            blockquote = document.create_element("blockquote")
            blockquote.class_name = "embedded-tweet"

            user_name_el = tweet.query_selector(USER_NAME)
            author_links = user_name_el.query_selector_all("a") if user_name_el is not None else []
            full_name = trim(author_links[0].text_content) if len(author_links) > 0 else ""
            handle = trim(author_links[1].text_content) if len(author_links) > 1 else ""

            tweet_text_el = tweet.query_selector(TWEET_TEXT)
            tweet_text = trim(tweet_text_el.text_content) if tweet_text_el is not None else ""

            if full_name or handle:
                cite = document.create_element("cite")
                cite.text_content = f"{full_name} {handle}" if handle else full_name
                blockquote.append_child(cite)
            if tweet_text:
                paragraph = document.create_element("p")
                paragraph.text_content = tweet_text
                blockquote.append_child(paragraph)

            tweet.replace_with(blockquote)

    def _convert_code_blocks(self, container: Element, document: Document) -> None:
        for block in container.query_selector_all(CODE_BLOCK):
            pre = block.query_selector("pre")
            code = block.query_selector("code")
            if pre is None or code is None:
                continue

            # The language comes from a class such as "language-bash", or from the block header.
            language_class = _LANGUAGE_CLASS.match(code.class_name)
            if language_class:
                language = language_class[1]
            else:
                language_span = block.query_selector("span")
                language = trim(language_span.text_content) if language_span is not None else ""

            new_pre = document.create_element("pre")
            new_code = document.create_element("code")
            if language:
                new_code.set_attribute("data-lang", language)
                new_code.class_name = f"language-{language}"
            new_code.text_content = code.text_content
            new_pre.append_child(new_code)
            block.replace_with(new_pre)

    def _convert_headers(self, container: Element, document: Document) -> None:
        """X articles use headings, but their content can be nested in spans and divs."""
        for header in container.query_selector_all("h1, h2, h3, h4, h5, h6"):
            text = trim(header.text_content)
            if not text:
                continue
            new_header = document.create_element(header.tag_name.lower())
            new_header.text_content = text
            header.replace_with(new_header)

    def _unwrap_linked_images(self, container: Element, document: Document) -> None:
        for img in container.query_selector_all(IMAGES):
            anchor = img.closest("a")
            if anchor is None or not container.contains(anchor):
                continue
            src = img.get_attribute("src") or ""
            alt = trim(_SPACES.replace(img.get_attribute("alt") or "", " ")) or "Image"
            clean_img = document.create_element("img")
            clean_img.set_attribute("src", self._upgrade_image_src(src))
            clean_img.set_attribute("alt", alt)
            anchor.replace_with(clean_img)

    def _upgrade_image_quality(self, container: Element) -> None:
        for img in container.query_selector_all(IMAGES):
            src = img.get_attribute("src")
            if src:
                img.set_attribute("src", self._upgrade_image_src(src))

    def _upgrade_image_src(self, src: str) -> str:
        if "&name=" in src:
            return _IMAGE_NAME.replace(src, "&name=large")
        if "?" in src:
            return f"{src}&name=large"
        return f"{src}?name=large"

    def _convert_draft_paragraphs(self, container: Element, document: Document) -> None:
        for div in container.query_selector_all(DRAFT_PARAGRAPHS):
            paragraph = document.create_element("p")
            for child in div.child_nodes:
                self._copy_inline(child, paragraph, document)
            div.replace_with(paragraph)

    def _copy_inline(self, node: Node, paragraph: Element, document: Document) -> None:
        """Copy a Draft.js node into ``paragraph``, keeping strong text, links and code."""
        if isinstance(node, Text):
            paragraph.append_child(document.create_text_node(node.data))
        elif isinstance(node, Element):
            tag = node.tag_name.lower()
            if tag in ("strong", "code"):
                el = document.create_element(tag)
                el.text_content = node.text_content
                paragraph.append_child(el)
            elif tag == "a":
                link = document.create_element("a")
                link.set_attribute("href", node.get_attribute("href") or "")
                link.text_content = node.text_content
                paragraph.append_child(link)
            else:
                for child in node.child_nodes:
                    self._copy_inline(child, paragraph, document)

    def _convert_bold_spans(self, container: Element, document: Document) -> None:
        for span in container.query_selector_all(BOLD_SPANS):
            strong = document.create_element("strong")
            strong.text_content = span.text_content
            span.replace_with(strong)

    def _remove_draft_attributes(self, container: Element) -> None:
        for el in container.query_selector_all(DRAFT_ATTRIBUTES):
            el.remove_attribute("data-offset-key")

    def _repair_surrogate_pairs(self, container: Element) -> None:
        """Join an emoji that Draft.js split, leaving its halves in neighbouring text nodes."""
        previous: Text | None = None
        for current in container.text_nodes():
            if previous is not None and previous.data and current.data:
                last, first = previous.data[-1], current.data[0]
                if "\ud800" <= last <= "\udbff" and "\udc00" <= first <= "\udfff":
                    previous.data = previous.data[:-1]
                    current.data = from_utf16(last + current.data)
            previous = current

    def _create_description(self) -> str:
        text = trim(self.article_container.text_content) if self.article_container is not None else ""
        return slice_utf16(text, 140, "...")
