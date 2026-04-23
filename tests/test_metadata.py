from pathlib import Path

from bs4 import BeautifulSoup

from pydefuddle.metadata import (
    extract_all,
    extract_author,
    extract_description,
    extract_domain,
    extract_image,
    extract_language,
    extract_published,
    extract_site_title,
    extract_title,
)

FIXTURES = Path(__file__).parent / "fixtures"


def soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def load_fixture(name: str) -> BeautifulSoup:
    html = (FIXTURES / name).read_text(encoding="utf-8")
    return BeautifulSoup(html, "lxml")


class TestExtractTitle:
    def test_prefers_og_title(self):
        s = soup('<html><head><meta property="og:title" content="OG Title"><title>Page Title</title></head></html>')
        assert extract_title(s, {}) == "OG Title"

    def test_falls_back_to_title_tag(self):
        s = soup("<html><head><title>Page Title</title></head></html>")
        assert extract_title(s, {}) == "Page Title"

    def test_strips_site_name_from_title(self):
        s = soup("<html><head><title>Article Title | Site Name</title></head></html>")
        assert extract_title(s, {}) == "Article Title"

    def test_strips_dash_separator(self):
        s = soup("<html><head><title>My Post - My Blog</title></head></html>")
        assert extract_title(s, {}) == "My Post"

    def test_falls_back_to_h1(self):
        s = soup("<html><body><h1>Heading Title</h1></body></html>")
        assert extract_title(s, {}) == "Heading Title"

    def test_schema_headline_used(self):
        assert extract_title(soup(""), {"headline": "Schema Headline"}) == "Schema Headline"

    def test_fixture_title(self):
        s = load_fixture("article_simple.html")
        assert extract_title(s, {}) == "How Python Works"

    def test_fixture_rich_metadata_title(self):
        s = load_fixture("metadata_rich.html")
        assert extract_title(s, {}) == "La Science du Café"


class TestExtractAuthor:
    def test_meta_author(self):
        s = soup('<html><head><meta name="author" content="Jane Doe"></head></html>')
        assert extract_author(s, {}) == "Jane Doe"

    def test_schema_author(self):
        assert extract_author(soup(""), {"author": {"name": "Schema Author"}}) == "Schema Author"

    def test_rel_author_element(self):
        s = soup('<html><body><a rel="author">Blog Author</a></body></html>')
        assert extract_author(s, {}) == "Blog Author"

    def test_fixture_author(self):
        s = load_fixture("article_simple.html")
        assert extract_author(s, {}) == "Jane Smith"

    def test_fixture_rich_metadata_author(self):
        s = load_fixture("metadata_rich.html")
        assert extract_author(s, {}) == "Marie Dupont"


class TestExtractPublished:
    def test_article_published_time(self):
        s = soup('<html><head><meta property="article:published_time" content="2024-01-15"></head></html>')
        assert extract_published(s, {}) == "2024-01-15"

    def test_time_element_datetime(self):
        s = soup('<html><body><time datetime="2024-03-20">March 20, 2024</time></body></html>')
        assert extract_published(s, {}) == "2024-03-20"

    def test_schema_date(self):
        assert extract_published(soup(""), {"datePublished": "2024-05-01"}) == "2024-05-01"

    def test_fixture_published(self):
        s = load_fixture("article_simple.html")
        assert extract_published(s, {}) == "2024-03-15"

    def test_fixture_rich_metadata_published(self):
        s = load_fixture("metadata_rich.html")
        assert "2024-06-01" in extract_published(s, {})


class TestExtractDescription:
    def test_og_description(self):
        s = soup('<html><head><meta property="og:description" content="Test description"></head></html>')
        assert extract_description(s, {}) == "Test description"

    def test_meta_description(self):
        s = soup('<html><head><meta name="description" content="Meta desc"></head></html>')
        assert extract_description(s, {}) == "Meta desc"

    def test_fixture_description(self):
        s = load_fixture("article_simple.html")
        assert "Python interpreter" in extract_description(s, {})


class TestExtractImage:
    def test_og_image(self):
        s = soup('<html><head><meta property="og:image" content="https://ex.com/img.jpg"></head></html>')
        assert extract_image(s, {}) == "https://ex.com/img.jpg"

    def test_fixture_rich_image(self):
        s = load_fixture("metadata_rich.html")
        assert extract_image(s, {}) == "https://example.com/coffee.jpg"


class TestExtractDomain:
    def test_from_url(self):
        assert extract_domain(soup(""), "https://example.com/article") == "example.com"

    def test_canonical_link(self):
        s = soup('<html><head><link rel="canonical" href="https://blog.example.com/post"></head></html>')
        assert extract_domain(s, "") == "blog.example.com"

    def test_fixture_domain(self):
        s = load_fixture("metadata_rich.html")
        assert extract_domain(s, "https://gastro.example.com/") == "gastro.example.com"


class TestExtractLanguage:
    def test_html_lang_attribute(self):
        s = soup('<html lang="de"><head></head><body></body></html>')
        assert extract_language(s, {}) == "de"

    def test_fixture_french(self):
        s = load_fixture("metadata_rich.html")
        assert extract_language(s, {}) == "fr"

    def test_fixture_english(self):
        s = load_fixture("article_simple.html")
        assert extract_language(s, {}) == "en"


class TestExtractSiteTitle:
    def test_og_site_name(self):
        s = soup('<html><head><meta property="og:site_name" content="My Blog"></head></html>')
        assert extract_site_title(s, {}) == "My Blog"

    def test_fixture_site_title(self):
        s = load_fixture("metadata_rich.html")
        assert extract_site_title(s, {}) == "Gastronomie Magazine"


class TestExtractAll:
    def test_returns_all_fields(self):
        s = load_fixture("metadata_rich.html")
        result = extract_all(s, "https://gastro.example.com/science-cafe")
        assert result["title"] == "La Science du Café"
        assert result["author"] == "Marie Dupont"
        assert "2024-06-01" in result["published"]
        assert result["language"] == "fr"
        assert result["domain"] == "gastro.example.com"
        assert result["site_title"] == "Gastronomie Magazine"
        assert result["image"] == "https://example.com/coffee.jpg"
