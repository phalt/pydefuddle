"""Port of upstream temml's ``src/symbols.js``. The table itself is in ``temml_tables.json``."""

from typing import Any

from pydefuddle.temml._tables import TABLES


def symbols() -> dict[str, dict[str, Any]]:
    """The symbol table, keyed by mode and then by name."""
    return TABLES.symbols
