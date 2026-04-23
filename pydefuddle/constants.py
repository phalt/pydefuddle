import re

# Semantic elements that are candidates for main content
ENTRY_POINT_ELEMENTS = ["main", "article", "[role='main']", "[role='article']"]

# Block-level HTML elements
BLOCK_ELEMENTS = {
    "address",
    "article",
    "aside",
    "blockquote",
    "canvas",
    "dd",
    "div",
    "dl",
    "dt",
    "fieldset",
    "figcaption",
    "figure",
    "footer",
    "form",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "hr",
    "li",
    "main",
    "nav",
    "noscript",
    "ol",
    "p",
    "pre",
    "section",
    "table",
    "tfoot",
    "thead",
    "tr",
    "ul",
}

# CSS selectors for elements that should always be removed
EXACT_SELECTORS = [
    "script",
    "style",
    "noscript",
    "link[rel='stylesheet']",
    "link[rel='preload']",
    "link[rel='prefetch']",
    # Navigation
    "nav",
    "[role='navigation']",
    "[role='banner']",
    "[role='contentinfo']",
    "[role='complementary']",
    # Standard structural noise
    "header",
    "footer",
    "aside",
    # Ads
    "[class*='ad-wrapper']",
    "[data-ad-wrapper]",
    "[data-ad-slot]",
    "[data-ad-unit]",
    ".ad",
    "#ad",
    ".ads",
    "#ads",
    ".adsbygoogle",
    "[class*='google-ad']",
    "[id*='google-ad']",
    # Social / sharing
    "[class*='share-buttons']",
    "[class*='sharing']",
    "[class*='social-links']",
    "[class*='social-share']",
    # Comments
    "#comments",
    ".comments",
    "[id='comments-section']",
    "[class='comments-section']",
    # Cookie / consent
    "[class*='cookie-notice']",
    "[class*='cookie-consent']",
    "[class*='gdpr']",
    "[id*='cookie-notice']",
    "[id*='cookie-consent']",
    "[id*='gdpr']",
    # Newsletter / subscribe
    "[class*='newsletter-signup']",
    "[class*='email-signup']",
    "[class*='subscribe-form']",
    # Paywalls
    "[class*='paywall']",
    "[id*='paywall']",
    "[class*='metered-content']",
    # Related / recommended
    "[class*='related-posts']",
    "[class*='recommended-articles']",
    "[class*='you-may-also']",
    # Popups / modals
    "[class*='modal']",
    "[class*='popup']",
    "[role='dialog']",
    # Print / skip links
    "[class*='skip-link']",
    "[class*='print-only']",
]

# Regex patterns matched against class and id attributes
# If any match, the element is a candidate for removal
PARTIAL_SELECTORS: list[re.Pattern] = [
    re.compile(r"\badvert(isement)?\b", re.I),
    re.compile(r"\bad[-_]", re.I),
    re.compile(r"\bsidebar\b", re.I),
    re.compile(r"\bcomments?\b", re.I),
    re.compile(r"\bpaywall\b", re.I),
    re.compile(r"\bmodal\b", re.I),
    re.compile(r"\bpopup\b", re.I),
    re.compile(r"\bcookie\b", re.I),
    re.compile(r"\bconsent\b", re.I),
    re.compile(r"\bnewsletter\b", re.I),
    re.compile(r"\bsubscribe\b", re.I),
    re.compile(r"\brelated\b", re.I),
    re.compile(r"\brecommended\b", re.I),
    re.compile(r"\bsocial[-_]", re.I),
    re.compile(r"\bshare[-_]", re.I),
    re.compile(r"\bwidget\b", re.I),
    re.compile(r"\bfooter\b", re.I),
    re.compile(r"\bcopyright\b", re.I),
    re.compile(r"\bpromo\b", re.I),
    re.compile(r"\bbanner\b", re.I),
    re.compile(r"\boverlay\b", re.I),
    re.compile(r"\bsponsored\b", re.I),
    re.compile(r"\baffiliate\b", re.I),
    re.compile(r"\btracking\b", re.I),
]

# Class/id fragments that indicate content-rich elements (boost score)
CONTENT_INDICATORS = [
    "article",
    "post",
    "entry",
    "content",
    "main",
    "body",
    "text",
    "story",
    "blog",
    "prose",
    "editorial",
]

# Class/id fragments that indicate non-content (penalise score)
NON_CONTENT_INDICATORS = [
    "nav",
    "sidebar",
    "footer",
    "header",
    "menu",
    "widget",
    "ad",
    "comment",
    "social",
    "share",
    "related",
    "recommended",
    "promo",
    "banner",
    "newsletter",
    "subscribe",
]

# Minimum image dimension to keep (pixels)
MIN_IMAGE_DIMENSION = 33

# Minimum word count before retry logic kicks in
MIN_WORD_COUNT = 200

# Programming languages for code block detection (subset of defuddle's 90+)
CODE_LANGUAGES = {
    "python",
    "javascript",
    "typescript",
    "java",
    "c",
    "cpp",
    "csharp",
    "go",
    "rust",
    "ruby",
    "php",
    "swift",
    "kotlin",
    "scala",
    "r",
    "shell",
    "bash",
    "sh",
    "zsh",
    "fish",
    "powershell",
    "ps1",
    "html",
    "css",
    "scss",
    "sass",
    "less",
    "sql",
    "mysql",
    "postgresql",
    "sqlite",
    "json",
    "yaml",
    "toml",
    "xml",
    "markdown",
    "dockerfile",
    "makefile",
    "nginx",
    "apache",
    "lua",
    "perl",
    "haskell",
    "elixir",
    "erlang",
    "clojure",
    "julia",
    "matlab",
    "fortran",
    "cobol",
    "assembly",
    "graphql",
    "protobuf",
}

# Allowed HTML attributes in cleaned output
ALLOWED_ATTRIBUTES = {
    "href",
    "src",
    "srcset",
    "alt",
    "title",
    "width",
    "height",
    "id",
    "class",
    "lang",
    "dir",
    "colspan",
    "rowspan",
    "data-lang",
    "data-language",
    "type",
    "start",
}

# Patterns that suggest content is actually metadata/boilerplate near article edges
TRAILING_CONTENT_PATTERNS = [
    re.compile(r"^\s*this article (originally )?appeared", re.I),
    re.compile(r"^\s*originally published", re.I),
    re.compile(r"^\s*copyright ©", re.I),
    re.compile(r"^\s*all rights reserved", re.I),
    re.compile(r"^\s*leave a (comment|reply)", re.I),
    re.compile(r"^\s*\d+\s+(likes?|comments?|shares?|views?)\s*$", re.I),
    re.compile(r"^\s*subscribe\b", re.I),
    re.compile(r"^\s*sign up\b", re.I),
    re.compile(r"^\s*follow us\b", re.I),
    re.compile(r"^\s*share this\b", re.I),
]
