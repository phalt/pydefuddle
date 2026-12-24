import pytest

from pydefuddle._url import InvalidURL, parse_url

BASE = "https://example.com/a/b?q#h"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("c", "https://example.com/a/c"),
        ("../c d?x y#z z", "https://example.com/c%20d?x%20y#z%20z"),
        ("?p", "https://example.com/a/b?p"),
        ("", "https://example.com/a/b?q"),
        ("//Other.COM", "https://other.com/"),
        (r"\c\d", "https://example.com/c/d"),
        ("https://one.com:443/%7Eé", "https://one.com/%7E%C3%A9"),
        ("HTTP://bücher.de", "http://xn--bcher-kva.de/"),
        ("mailto:A@b.c", "mailto:A@b.c"),
        ("javascript:alert(1)", "javascript:alert(1)"),
    ],
)
def test_resolution(url: str, expected: str):
    assert parse_url(url, BASE).href == expected


@pytest.mark.parametrize("url", ["https://", "https://a b/", "https://a:99999/", "https://[::1"])
def test_invalid(url: str):
    with pytest.raises(InvalidURL):
        parse_url(url)
