from pathlib import Path

import pytest

from pydefuddle import Defuddle, DefuddleOptions, defuddle

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class TestBasicExtraction:
    def test_returns_defuddle_result(self):
        html = load_fixture("article_simple.html")
        result = defuddle(html)
        assert result.content
        assert result.markdown

    def test_removes_header_nav(self):
        html = load_fixture("article_simple.html")
        result = defuddle(html)
        assert "<nav>" not in result.content
        assert "<header>" not in result.content

    def test_removes_footer(self):
        html = load_fixture("article_simple.html")
        result = defuddle(html)
        assert "All rights reserved" not in result.content

    def test_removes_sidebar(self):
        html = load_fixture("article_simple.html")
        result = defuddle(html)
        assert "Popular Posts" not in result.content

    def test_removes_newsletter(self):
        html = load_fixture("article_simple.html")
        result = defuddle(html)
        assert "Subscribe to our newsletter" not in result.content

    def test_preserves_article_content(self):
        html = load_fixture("article_simple.html")
        result = defuddle(html)
        assert "Python" in result.content or "Python" in result.markdown

    def test_word_count_positive(self):
        html = load_fixture("article_simple.html")
        result = defuddle(html)
        assert result.word_count > 0

    def test_parse_time_positive(self):
        html = load_fixture("article_simple.html")
        result = defuddle(html)
        assert result.parse_time >= 0


class TestAdRemoval:
    def test_removes_ad_wrapper(self):
        html = load_fixture("article_with_ads.html")
        result = defuddle(html)
        assert "adsbygoogle" not in result.content
        assert "Advertisement here" not in result.content

    def test_removes_sidebar_widget(self):
        html = load_fixture("article_with_ads.html")
        result = defuddle(html)
        assert "Recent Posts" not in result.content

    def test_removes_hidden_modal(self):
        html = load_fixture("article_with_ads.html")
        result = defuddle(html)
        assert "Subscribe now!" not in result.content

    def test_removes_comments_section(self):
        html = load_fixture("article_with_ads.html")
        result = defuddle(html)
        assert "No comments yet" not in result.content

    def test_removes_related_posts(self):
        html = load_fixture("article_with_ads.html")
        result = defuddle(html)
        assert "You might also like" not in result.content

    def test_preserves_main_article(self):
        html = load_fixture("article_with_ads.html")
        result = defuddle(html)
        assert "Memory management" in result.content or "Memory management" in result.markdown

    def test_preserves_headings(self):
        html = load_fixture("article_with_ads.html")
        result = defuddle(html)
        assert "Garbage Collector" in result.content or "Garbage Collector" in result.markdown


class TestCodeBlocks:
    def test_code_blocks_preserved(self):
        html = load_fixture("code_blocks.html")
        result = defuddle(html)
        assert "squares" in result.markdown
        assert "```" in result.markdown

    def test_code_language_detected(self):
        html = load_fixture("code_blocks.html")
        result = defuddle(html)
        assert "```python" in result.markdown

    def test_code_tabs_normalized(self):
        html = load_fixture("code_blocks.html")
        result = defuddle(html)
        assert "\t" not in result.markdown

    def test_decorator_example_preserved(self):
        html = load_fixture("code_blocks.html")
        result = defuddle(html)
        assert "timer" in result.markdown


class TestMarkdownOutput:
    def test_headings_use_atx_style(self):
        html = load_fixture("article_simple.html")
        result = defuddle(html)
        assert "#" in result.markdown

    def test_markdown_has_no_triple_blank_lines(self):
        html = load_fixture("article_simple.html")
        result = defuddle(html)
        assert "\n\n\n" not in result.markdown

    def test_no_markdown_option(self):
        html = load_fixture("article_simple.html")
        result = defuddle(html, markdown=False)
        assert result.markdown == ""
        assert result.content


class TestOptions:
    def test_content_selector_override(self):
        html = load_fixture("article_simple.html")
        result = defuddle(html, content_selector="article")
        assert result.content
        assert "Popular Posts" not in result.content

    def test_debug_mode_returns_removals(self):
        html = load_fixture("article_with_ads.html")
        result = defuddle(html, debug=True)
        assert result.debug is not None
        assert len(result.debug) > 0

    def test_debug_off_returns_none(self):
        html = load_fixture("article_simple.html")
        result = defuddle(html, debug=False)
        assert result.debug is None

    def test_class_interface(self):
        html = load_fixture("article_simple.html")
        opts = DefuddleOptions(markdown=True, debug=False)
        d = Defuddle(html, options=opts)
        result = d.parse()
        assert result.content
        assert result.markdown


class TestMinimalHtml:
    def test_plain_paragraph(self):
        html = "<html><body><p>Hello world, this is a test of the defuddle system.</p></body></html>"
        result = defuddle(html)
        assert "Hello world" in result.content or "Hello world" in result.markdown

    def test_empty_html_does_not_crash(self):
        result = defuddle("")
        assert result is not None

    def test_no_article_falls_back_gracefully(self):
        html = "<html><body><div><p>Some content here that is meaningful.</p></div></body></html>"
        result = defuddle(html)
        assert result.content


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ('<span data-tex="x^2">f</span>', "a f b"),
        ('<span class="mwe-math-element"><img alt="x^2" src="/q.png"></span>', "a ![x^2](https://e.com/q.png) b"),
        ('<span data-tex="x^2">f</span> <math><mi>y</mi></math>', "a $y$ b"),
    ],
)
def test_math_wrappers_are_kept_unless_the_page_has_math_markup(html: str, expected: str):
    text = "The quick brown fox jumps over the lazy dog. " * 20
    result = defuddle(f"<article><p>{text}</p><p>a {html} b</p><p>{text}</p></article>", url="https://e.com/")
    assert result.markdown.split("\n\n")[1] == expected
