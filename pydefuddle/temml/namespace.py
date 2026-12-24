"""Port of upstream temml's ``src/Namespace.js``."""

from typing import Any

from pydefuddle.temml.errors import ParseError

_MISSING = object()


class Namespace:
    """Nameable things such as macros, set globally or local to a group, with an undo stack."""

    def __init__(self, builtins: dict[str, Any] | None = None, global_macros: dict[str, Any] | None = None):
        self.current = global_macros if global_macros is not None else {}
        self.builtins = builtins if builtins is not None else {}
        self.undef_stack: list[dict[str, Any]] = []

    def begin_group(self) -> None:
        self.undef_stack.append({})

    def end_group(self) -> None:
        if not self.undef_stack:
            raise ParseError(
                "Unbalanced namespace destruction: attempt to pop global namespace; please report this as a bug"
            )
        undefs = self.undef_stack.pop()
        for undef, value in undefs.items():
            if value is _MISSING:
                self.current.pop(undef, None)
            else:
                self.current[undef] = value

    def has(self, name: str) -> bool:
        return name in self.current or name in self.builtins

    def get(self, name: str) -> Any:
        """The current value of a name, or ``None`` when it has none."""
        if name in self.current:
            return self.current[name]
        return self.builtins.get(name)

    def set(self, name: str, value: Any, is_global: bool = False) -> None:
        if is_global:
            # A global set is a set in every group, so drop any undo for this name and add one
            # with the new value, in case a later local set overrides it in this environment.
            for undo in self.undef_stack:
                undo.pop(name, None)
            if self.undef_stack:
                self.undef_stack[-1][name] = value
        else:
            # Undo this set at the end of the group, unless an older undo is already in place.
            top = self.undef_stack[-1] if self.undef_stack else None
            if top is not None and name not in top:
                top[name] = self.current.get(name, _MISSING)
        self.current[name] = value
