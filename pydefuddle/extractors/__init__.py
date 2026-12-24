"""Site extractors. Port of upstream ``src/extractor-registry.ts``."""

import logging
from collections.abc import Callable
from typing import Any

from pydefuddle._js import JsRegExp, js_re
from pydefuddle._url import InvalidURL, parse_url
from pydefuddle.dom import Document
from pydefuddle.extractors._base import BaseExtractor, ExtractorOptions, ExtractorResult
from pydefuddle.extractors.bbcode_data import BbcodeDataExtractor
from pydefuddle.extractors.bilibili import BilibiliExtractor
from pydefuddle.extractors.bluesky import BlueskyExtractor
from pydefuddle.extractors.c2_wiki import C2WikiExtractor
from pydefuddle.extractors.chatgpt import ChatGPTExtractor
from pydefuddle.extractors.claude import ClaudeExtractor
from pydefuddle.extractors.discourse import DiscourseExtractor
from pydefuddle.extractors.gemini import GeminiExtractor
from pydefuddle.extractors.github import GitHubExtractor
from pydefuddle.extractors.gmail import GmailExtractor
from pydefuddle.extractors.grok import GrokExtractor
from pydefuddle.extractors.hackernews import HackerNewsExtractor
from pydefuddle.extractors.leetcode import LeetCodeExtractor
from pydefuddle.extractors.linkedin import LinkedInExtractor
from pydefuddle.extractors.lwn import LwnExtractor
from pydefuddle.extractors.mastodon import MastodonExtractor
from pydefuddle.extractors.medium import MediumExtractor
from pydefuddle.extractors.nytimes import NytimesExtractor
from pydefuddle.extractors.reddit import RedditExtractor
from pydefuddle.extractors.substack import SubstackExtractor
from pydefuddle.extractors.threads import ThreadsExtractor
from pydefuddle.extractors.twitter import TwitterExtractor
from pydefuddle.extractors.wikipedia import WikipediaExtractor
from pydefuddle.extractors.x_article import XArticleExtractor
from pydefuddle.extractors.x_oembed import XOembedExtractor
from pydefuddle.extractors.youtube import YoutubeExtractor

__all__ = ["BaseExtractor", "ExtractorOptions", "ExtractorResult", "extractor_type", "find_extractor"]

logger = logging.getLogger("pydefuddle")

# A string matches part of the host name. A regular expression matches the URL. The first extractor
# that accepts the page is used, so the order matters.
_EXTRACTORS: list[tuple[tuple[str | JsRegExp, ...], type[BaseExtractor]]] = [
    (("x.com", "twitter.com"), XArticleExtractor),
    (("twitter.com", js_re(r"/\/x\.com\/.*/")), TwitterExtractor),
    (("x.com", "twitter.com"), XOembedExtractor),
    (("mail.google.com",), GmailExtractor),
    (("reddit.com",), RedditExtractor),
    (("youtube.com", "youtu.be", js_re(r"/youtube\.com\/watch\?v=.*/"), js_re(r"/youtu\.be\/.*/")), YoutubeExtractor),
    (("bilibili.com", js_re(r"/www\.bilibili\.com\/video\/BV[0-9A-Za-z]+/")), BilibiliExtractor),
    (("news.ycombinator.com",), HackerNewsExtractor),
    ((js_re(r"/^https?:\/\/chatgpt\.com\/(c|share)\/.*/"),), ChatGPTExtractor),
    (("claude.ai",), ClaudeExtractor),
    ((js_re(r"/^https?:\/\/grok\.com\/(chat|share)(\/.*)?$/"),), GrokExtractor),
    ((js_re(r"/^https?:\/\/gemini\.google\.com\/app\/.*/"),), GeminiExtractor),
    (("github.com",), GitHubExtractor),
    (("linkedin.com",), LinkedInExtractor),
    (("threads.net", "threads.com"), ThreadsExtractor),
    (("bsky.app",), BlueskyExtractor),
    (("medium.com", js_re(r"/\.medium\.com/")), MediumExtractor),
    (("wiki.c2.com",), C2WikiExtractor),
    (("substack.com",), SubstackExtractor),
    (("nytimes.com",), NytimesExtractor),
    (("wikipedia.org",), WikipediaExtractor),
    ((js_re(r"/\/@[^/]+\/\d+/"),), MastodonExtractor),
    ((js_re(r"/\/t\/[^/]+\/\d+/"),), DiscourseExtractor),
    (("leetcode.com",), LeetCodeExtractor),
    (("lwn.net",), LwnExtractor),
    ((js_re(r"/.*/"),), BbcodeDataExtractor),
]


def extractor_type(extractor: BaseExtractor) -> str:
    return type(extractor).__name__.replace("Extractor", "").lower()


def find_extractor(
    document: Document,
    url: str,
    schema_org_data: Any,
    options: ExtractorOptions,
    accepts: Callable[[BaseExtractor], bool] = lambda extractor: extractor.can_extract(),
) -> BaseExtractor | None:
    try:
        host = parse_url(url).hostname or ""
    except InvalidURL:
        return None
    try:
        for patterns, extractor_class in _EXTRACTORS:
            if any(p in host if isinstance(p, str) else p.test(url) for p in patterns):
                extractor = extractor_class(document, url, schema_org_data, options)
                if accepts(extractor):
                    return extractor
    except Exception:
        # The generic pipeline still works when a site changes its markup.
        logger.warning("Error in a site extractor for %s", url, exc_info=True)
    return None
