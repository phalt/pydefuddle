"""The symbol, macro and lookup tables of temml, dumped by ``parity/dump-temml-tables.mjs``."""

import json
from pathlib import Path
from typing import Any

from pydefuddle._js import utf16

_PATH = Path(__file__).resolve().parent.parent / "data" / "temml_tables.json"


def _to_utf16(value: Any) -> Any:
    """Keys and values with one character per UTF-16 unit, as the JavaScript tables have."""
    if isinstance(value, str):
        return utf16(value)
    if isinstance(value, dict):
        return {utf16(key): _to_utf16(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_to_utf16(item) for item in value]
    return value


class _Tables:
    """Loads the tables on the first read, so importing pydefuddle stays cheap."""

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)
        data = _to_utf16(json.loads(_PATH.read_text(encoding="utf-8")))
        self.__dict__.update(data)
        return self.__dict__[name]


TABLES = _Tables()
