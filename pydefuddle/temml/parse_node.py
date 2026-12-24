"""Port of upstream temml's ``src/parseNode.js``."""

from typing import Any

from pydefuddle.temml._tables import TABLES


def assert_node_type(node: Any, node_type: str) -> Any:
    if node is None or node.type != node_type:
        got = f"node of type {node.type}" if node is not None else str(node)
        raise AssertionError(f"Expected node of type {node_type}, but got {got}")
    return node


def assert_symbol_node_type(node: Any) -> Any:
    typed_node = check_symbol_node_type(node)
    if not typed_node:
        got = f"node of type {node.type}" if node is not None else str(node)
        raise AssertionError(f"Expected node of symbol group type, but got {got}")
    return typed_node


def check_symbol_node_type(node: Any) -> Any:
    if node is not None and (node.type in ("atom", "delimiter") or node.type in TABLES.NON_ATOMS):
        return node
    return None
