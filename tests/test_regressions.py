"""Bugs found in pydefuddle 0.1.0, before it was ported from upstream."""

from pydefuddle import defuddle

TEXT = "The quick brown fox jumps over the lazy dog near the river bank. " * 12


def test_overflow_hidden_is_not_hidden():
    result = defuddle(f'<body><article class="overflow-hidden"><p>{TEXT}</p></article></body>')
    assert "quick brown fox" in result.markdown


def test_partial_opacity_is_not_hidden():
    result = defuddle(f'<body><article><p>{TEXT}</p><p style="opacity: 0.5">Half visible text.</p></article></body>')
    assert "Half visible text." in result.markdown


def test_content_inside_a_header_is_kept():
    result = defuddle(f"<body><header><article><h1>Title</h1><p>{TEXT}</p></article></header></body>")
    assert "quick brown fox" in result.markdown


def test_deeply_nested_page():
    depth = 1500
    result = defuddle(f"<body><article>{'<div>' * depth}<p>{TEXT}</p>{'</div>' * depth}</article></body>")
    assert "quick brown fox" in result.markdown
