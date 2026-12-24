"""Port of upstream temml's ``src/functions/html.js``."""

from typing import Any

from pydefuddle._js import js_re, trim
from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml._nodes import Node
from pydefuddle.temml.define import define_function, ordargument
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.parse_node import assert_node_type

_WHITESPACE = js_re(r"/\s+/")


def _handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    func_name = context.funcName
    value = assert_node_type(args[0], "raw").string

    if parser.settings.strict:
        raise ParseError(f'Function "{func_name}" is disabled in strict mode', context.token)

    attributes: dict[str, str] = {}

    if func_name == "\\class":
        attributes["class"] = value
        trust_context = {"command": "\\class", "class": value}
    elif func_name == "\\id":
        attributes["id"] = value
        trust_context = {"command": "\\id", "id": value}
    elif func_name == "\\style":
        attributes["style"] = value
        trust_context = {"command": "\\style", "style": value}
    elif func_name == "\\data":
        for item in value.split(","):
            key_val = item.split("=")
            if len(key_val) != 2:
                raise ParseError("Error parsing key-value for \\data")
            attributes["data-" + trim(key_val[0])] = trim(key_val[1])
        trust_context = {"command": "\\data", "attributes": attributes}
    else:
        raise AssertionError("Unrecognized html command")

    if not parser.settings.is_trusted(trust_context):
        raise ParseError(f'Function "{func_name}" is not trusted', context.token)
    return Node(type="html", mode=parser.mode, attributes=attributes, body=ordargument(args[1]))


def _mathml_builder(group: Any, style: Any) -> Any:
    element = mml.build_expression_row(group.body, style)

    classes = []
    if group.attributes.get("class"):
        classes.extend(_WHITESPACE.split(trim(group.attributes["class"])))
    element.classes = classes

    for attr, value in group.attributes.items():
        if attr != "class":
            element.set_attribute(attr, value)

    return element


define_function(
    ["\\class", "\\id", "\\style", "\\data"],
    {"numArgs": 2, "argTypes": ["raw", "original"], "allowedInText": True},
    _handler,
    _mathml_builder,
    "html",
)
