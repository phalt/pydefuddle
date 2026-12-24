from dataclasses import dataclass, field


@dataclass
class DefuddleOptions:
    debug: bool = False
    markdown: bool = True
    content_selector: str | None = None
    remove_exact_selectors: bool = True
    remove_partial_selectors: bool = True
    remove_hidden_elements: bool = True
    remove_low_scoring: bool = True
    remove_small_images: bool = True
    remove_content_patterns: bool = True
    remove_images: bool = False
    standardize: bool = True


@dataclass
class DebugRemoval:
    """One removed element. ``name`` is the pipeline step."""

    name: str
    selector: str = ""
    reason: str = ""
    count: int = 1
    text: str = ""


@dataclass
class DefuddleResult:
    content: str
    markdown: str
    title: str = ""
    author: str = ""
    published: str = ""
    description: str = ""
    image: str = ""
    favicon: str = ""
    domain: str = ""
    language: str = ""
    site_title: str = ""
    word_count: int = 0
    parse_time: float = 0.0
    debug: list[DebugRemoval] | None = field(default=None)
