"""Port of upstream temml's ``src/defineFunction.js``, ``src/defineEnvironment.js`` and ``src/defineMacro.js``."""

from collections.abc import Callable
from typing import Any

# All registered functions, environments, MathML builders and global macros.
FUNCTIONS: dict[str, Any] = {}
ENVIRONMENTS: dict[str, Any] = {}
MATHML_GROUP_BUILDERS: dict[str, Callable] = {}
MACROS: dict[str, Any] = {}


class FunctionSpec:
    """What the parser needs to know about a function before it calls its handler."""

    __slots__ = (
        "type",
        "num_args",
        "arg_types",
        "allowed_in_argument",
        "allowed_in_text",
        "allowed_in_math",
        "num_optional_args",
        "infix",
        "primitive",
        "handler",
    )

    def __init__(self, node_type: str | None, props: dict[str, Any], handler: Callable | None):
        self.type = node_type
        self.num_args = props.get("numArgs")
        self.arg_types = props.get("argTypes")
        self.allowed_in_argument = bool(props.get("allowedInArgument"))
        self.allowed_in_text = bool(props.get("allowedInText"))
        allowed_in_math = props.get("allowedInMath")
        self.allowed_in_math = True if allowed_in_math is None else allowed_in_math
        self.num_optional_args = props.get("numOptionalArgs") or 0
        self.infix = bool(props.get("infix"))
        self.primitive = bool(props.get("primitive"))
        self.handler = handler


class EnvironmentSpec:
    """What the parser needs to know about an environment before it calls its handler."""

    __slots__ = ("type", "num_args", "allowed_in_text", "num_optional_args", "handler", "arg_types", "primitive")

    def __init__(self, node_type: str, props: dict[str, Any], handler: Callable):
        self.type = node_type
        self.num_args = props.get("numArgs") or 0
        self.allowed_in_text = False
        self.num_optional_args = 0
        self.handler = handler
        # An environment has no argument types and is never primitive; upstream reads both.
        self.arg_types = None
        self.primitive = False


def define_function(
    names: list[str],
    props: dict[str, Any],
    handler: Callable | None = None,
    mathml_builder: Callable | None = None,
    node_type: str | None = None,
) -> None:
    data = FunctionSpec(node_type, props, handler)
    for name in names:
        FUNCTIONS[name] = data
    if node_type and mathml_builder:
        MATHML_GROUP_BUILDERS[node_type] = mathml_builder


def define_function_builders(node_type: str, mathml_builder: Callable) -> None:
    """Register only the MathML builder, for a node the parser itself creates."""

    def handler(context: Any, args: list, opt_args: list) -> Any:
        raise AssertionError("Should never be called.")

    define_function([], {"numArgs": 0}, handler, mathml_builder, node_type)


def define_environment(
    names: list[str],
    props: dict[str, Any],
    handler: Callable,
    mathml_builder: Callable | None = None,
    node_type: str = "",
) -> None:
    data = EnvironmentSpec(node_type, props, handler)
    for name in names:
        ENVIRONMENTS[name] = data
    if mathml_builder:
        MATHML_GROUP_BUILDERS[node_type] = mathml_builder


def define_macro(name: str, body: Any) -> None:
    MACROS[name] = body


def normalize_argument(arg: Any) -> Any:
    return arg.body[0] if arg.type == "ordgroup" and len(arg.body) == 1 else arg


def ordargument(arg: Any) -> list:
    """The MathML builders take a list of elements, so normalize the kinds of argument."""
    return arg.body if arg.type == "ordgroup" else [arg]
