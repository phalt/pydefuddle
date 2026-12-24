"""JavaScript semantics that Python's ``re`` and ``str`` don't share."""

import pytest

from pydefuddle._js import decode_uri_component, js_re, parse_int, trim


@pytest.mark.parametrize(
    ("literal", "text", "expected"),
    [
        (r"/^\s+$/", "\ufeff\xa0", True),
        (r"/^\s+$/", "\x1c\x85", False),  # whitespace in Python only
        (r"/a$/", "a\n", False),  # Python's $ also matches before a final newline
        (r"/^b/m", "a\u2028b", True),
        (r"/^\d$/", "\u0661", False),
        (r"/^\w$/", "\u00e9", False),
        (r"/k/i", "\u212a", False),
        (r"/É/i", "é", True),
        (r"/^.$/", "\r", False),
        (r"/^[^]$/", "\n", True),
        (r"/[\p{L}\p{N}]/", "\u00e9", True),
        (r"/^[[\]]+$/", "[]", True),
    ],
)
def test_matching(literal: str, text: str, expected: bool):
    assert js_re(literal).test(text) is expected


@pytest.mark.parametrize(
    ("literal", "replacement", "text", "expected"),
    [
        (r"/b/", "x", "bb", "xb"),
        (r"/b/g", "[$&]", "abb", "a[b][b]"),
        (r"/(a)(z)?/g", "$1$2!", "aa", "a!a!"),
        (r"/^/gm", "> ", "a\n\nb", "> a\n> \n> b"),
        (r"/|b/g", "", "abc", "abc"),  # an empty match does not retry at the same position
        (r"/x/", r"\1", "x", r"\1"),
    ],
)
def test_replace(literal: str, replacement: str, text: str, expected: str):
    assert js_re(literal).replace(text, replacement) == expected


def test_helpers():
    assert trim("\ufeff a \x1c") == "a \x1c"
    assert parse_int("12px") == 12
    assert parse_int("px") is None
    assert decode_uri_component("%C3%A9") == "é"
    with pytest.raises(ValueError):
        decode_uri_component("%zz")
