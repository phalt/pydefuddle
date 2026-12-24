"""Parse nodes, which upstream builds as plain JavaScript objects with free-form fields."""

from typing import Any


class Node:
    """An object whose missing fields read as ``None``, as an undefined property does."""

    def __init__(self, **fields: Any):
        self.__dict__.update(fields)

    def __getattr__(self, name: str) -> None:
        if name.startswith("__"):
            raise AttributeError(name)
        return None

    def __contains__(self, name: str) -> bool:
        return name in self.__dict__

    def __repr__(self) -> str:
        return f"Node({', '.join(f'{k}={v!r}' for k, v in self.__dict__.items())})"


def prop(value: Any, name: str) -> Any:
    """``value.name`` as JavaScript reads it: ``None`` when the value has no such property."""
    if value is None:
        raise TypeError(f"Cannot read properties of null (reading '{name}')")
    return getattr(value, name, None)


def length(value: Any) -> Any:
    """``value.length``: the length of a list, or ``None`` for anything else."""
    return len(value) if isinstance(value, list) else None


class Args(list):
    """A function's arguments as a JavaScript array: an index past the end reads as ``None``."""

    def __getitem__(self, index: Any) -> Any:
        if isinstance(index, int) and index >= len(self):
            return None
        return super().__getitem__(index)
