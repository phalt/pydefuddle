"""The shape shared by the element standardization rules."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from pydefuddle.dom import Document, Element


@dataclass(frozen=True)
class ElementRule:
    """Replace each match of `selector` with the element that `transform` returns.

    `element` is the tag name the rule produces. The rule runs only when something matches `fast_check`.
    That changes results where `selector` matches more than `fast_check` does, so it is not only a speed-up.
    """

    selector: str
    element: str
    transform: Callable[[Element, Document], Element]
    fast_check: str | None = None
