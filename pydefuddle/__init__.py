from pydefuddle.defuddle import Defuddle
from pydefuddle.types import DefuddleOptions, DefuddleResult


def defuddle(html: str, url: str = "", **kwargs) -> DefuddleResult:
    """Convenience wrapper: extract and clean content from an HTML string."""
    options = DefuddleOptions(**kwargs)
    return Defuddle(html, url=url, options=options).parse()


__all__ = ["Defuddle", "DefuddleOptions", "DefuddleResult", "defuddle"]
