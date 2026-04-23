import time

from bs4 import BeautifulSoup, Tag

from pydefuddle import metadata as meta_module
from pydefuddle.elements.code import process_code_blocks
from pydefuddle.elements.footnotes import process_footnotes
from pydefuddle.elements.images import process_images
from pydefuddle.markdown import html_to_markdown
from pydefuddle.removals.hidden import remove_hidden_elements
from pydefuddle.removals.scoring import find_content_element, remove_low_scoring
from pydefuddle.removals.selectors import remove_by_exact_selectors, remove_by_partial_selectors
from pydefuddle.standardize import standardize
from pydefuddle.types import DebugRemoval, DefuddleOptions, DefuddleResult


class Defuddle:
    def __init__(self, html: str, url: str = "", options: DefuddleOptions | None = None):
        self.html = html
        self.url = url
        self.options = options or DefuddleOptions()

    def _make_soup(self) -> BeautifulSoup:
        try:
            return BeautifulSoup(self.html, "lxml")
        except Exception:
            return BeautifulSoup(self.html, "html.parser")

    def _extract_content(self, soup: BeautifulSoup, opts: DefuddleOptions) -> tuple[str, list[DebugRemoval]]:
        debug_removals: list[DebugRemoval] = []

        # Phase 1: remove obvious noise before content scoring
        debug_removals += remove_by_exact_selectors(soup, opts.debug)
        debug_removals += remove_by_partial_selectors(soup, opts.debug)

        if opts.remove_hidden_elements:
            debug_removals += remove_hidden_elements(soup, opts.debug)

        # Phase 2: find the primary content element
        if opts.content_selector:
            content_el = soup.select_one(opts.content_selector)
            if content_el and not isinstance(content_el, Tag):
                content_el = None
        else:
            content_el = find_content_element(soup)

        # Phase 3: remove low-scoring blocks
        if opts.remove_low_scoring:
            debug_removals += remove_low_scoring(soup, content_el, opts.debug)

        # Phase 4: process specialised elements
        process_images(soup, remove_small=opts.remove_small_images)
        process_code_blocks(soup)
        process_footnotes(soup)

        # Phase 5: standardize structure
        standardize(soup)

        # Prefer the identified content element; fall back to body
        if content_el and isinstance(content_el, Tag) and content_el.parent:
            return str(content_el), debug_removals
        body = soup.body
        if body:
            return str(body), debug_removals
        return str(soup), debug_removals

    def parse(self) -> DefuddleResult:
        start = time.perf_counter()

        # Parse metadata from the original HTML (before cleanup)
        soup_meta = self._make_soup()
        meta = meta_module.extract_all(soup_meta, self.url)

        # Parse content
        soup = self._make_soup()
        opts = self.options
        content_html, debug_removals = self._extract_content(soup, opts)

        word_count = len(BeautifulSoup(content_html, "html.parser").get_text().split())

        # Retry with relaxed options if content is too short
        if word_count < 200 and opts.remove_low_scoring:
            relaxed = DefuddleOptions(
                debug=opts.debug,
                markdown=opts.markdown,
                remove_low_scoring=False,
                remove_small_images=opts.remove_small_images,
                remove_hidden_elements=opts.remove_hidden_elements,
                content_selector=opts.content_selector,
            )
            soup2 = self._make_soup()
            content_html2, _ = self._extract_content(soup2, relaxed)
            word_count2 = len(BeautifulSoup(content_html2, "html.parser").get_text().split())
            if word_count2 > word_count:
                content_html = content_html2
                word_count = word_count2

        md = html_to_markdown(content_html) if opts.markdown else ""

        parse_time = (time.perf_counter() - start) * 1000

        return DefuddleResult(
            content=content_html,
            markdown=md,
            title=meta["title"],
            author=meta["author"],
            published=meta["published"],
            description=meta["description"],
            image=meta["image"],
            favicon=meta["favicon"],
            domain=meta["domain"],
            language=meta["language"],
            site_title=meta["site_title"],
            word_count=word_count,
            parse_time=round(parse_time, 2),
            debug=debug_removals if opts.debug else None,
        )
