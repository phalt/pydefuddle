from dataclasses import dataclass, field
from typing import Optional


@dataclass
class DefuddleOptions:
    debug: bool = False
    markdown: bool = True
    remove_low_scoring: bool = True
    remove_small_images: bool = True
    remove_hidden_elements: bool = True
    content_selector: Optional[str] = None


@dataclass
class DebugRemoval:
    name: str
    selector: str
    reason: str
    count: int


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
    debug: Optional[list[DebugRemoval]] = field(default=None)
