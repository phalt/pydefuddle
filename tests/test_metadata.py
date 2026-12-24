from pathlib import Path

from pydefuddle import DefuddleResult, defuddle

FIXTURES = Path(__file__).parent / "fixtures"


def page(html: str, url: str = "") -> DefuddleResult:
    return defuddle(html, url=url, markdown=False)


def load_fixture(name: str, url: str = "") -> DefuddleResult:
    return page((FIXTURES / name).read_text(encoding="utf-8"), url)


def schema(json: str) -> str:
    return f'<html><head><script type="application/ld+json">{json}</script></head></html>'


class TestExtractTitle:
    def test_prefers_og_title(self):
        result = page(
            '<html><head><meta property="og:title" content="OG Title"><title>Page Title</title></head></html>'
        )
        assert result.title == "OG Title"

    def test_falls_back_to_title_tag(self):
        result = page("<html><head><title>Page Title</title></head></html>")
        assert result.title == "Page Title"

    def test_strips_known_site_name_from_title(self):
        site = '<meta property="og:site_name" content="Site Name">'
        result = page(f"<html><head>{site}<title>Article Title | Site Name</title></head></html>")
        assert result.title == "Article Title"

    def test_keeps_text_after_a_dash_when_the_site_name_is_unknown(self):
        result = page("<html><head><title>My Post - My Blog</title></head></html>")
        assert result.title == "My Post - My Blog"

    def test_falls_back_to_h1(self):
        result = page("<html><body><h1>Heading Title</h1></body></html>")
        assert result.title == "Heading Title"

    def test_schema_headline_used(self):
        assert page(schema('{"headline": "Schema Headline"}')).title == "Schema Headline"

    def test_fixture_title(self):
        result = load_fixture("article_simple.html")
        assert result.title == "How Python Works"

    def test_fixture_rich_metadata_title(self):
        result = load_fixture("metadata_rich.html")
        assert result.title == "La Science du Café"


class TestExtractAuthor:
    def test_meta_author(self):
        result = page('<html><head><meta name="author" content="Jane Doe"></head></html>')
        assert result.author == "Jane Doe"

    def test_schema_author(self):
        assert page(schema('{"author": {"name": "Schema Author"}}')).author == "Schema Author"

    def test_rel_author_element(self):
        result = page('<html><body><a rel="author">Blog Author</a></body></html>')
        assert result.author == "Blog Author"

    def test_fixture_author(self):
        result = load_fixture("article_simple.html")
        assert result.author == "Jane Smith"

    def test_fixture_rich_metadata_author(self):
        result = load_fixture("metadata_rich.html")
        assert result.author == "Marie Dupont"


class TestExtractPublished:
    def test_article_published_time(self):
        result = page('<html><head><meta property="article:published_time" content="2024-01-15"></head></html>')
        assert result.published == "2024-01-15"

    def test_time_element_datetime(self):
        result = page('<html><body><time datetime="2024-03-20">March 20, 2024</time></body></html>')
        assert result.published == "2024-03-20"

    def test_schema_date(self):
        assert page(schema('{"datePublished": "2024-05-01"}')).published == "2024-05-01"

    def test_fixture_published(self):
        result = load_fixture("article_simple.html")
        assert result.published == "2024-03-15"

    def test_fixture_rich_metadata_published(self):
        result = load_fixture("metadata_rich.html")
        assert "2024-06-01" in result.published


class TestExtractDescription:
    def test_og_description(self):
        result = page('<html><head><meta property="og:description" content="Test description"></head></html>')
        assert result.description == "Test description"

    def test_meta_description(self):
        result = page('<html><head><meta name="description" content="Meta desc"></head></html>')
        assert result.description == "Meta desc"

    def test_fixture_description(self):
        result = load_fixture("article_simple.html")
        assert "Python interpreter" in result.description


class TestExtractImage:
    def test_og_image(self):
        result = page('<html><head><meta property="og:image" content="https://ex.com/img.jpg"></head></html>')
        assert result.image == "https://ex.com/img.jpg"

    def test_fixture_rich_image(self):
        result = load_fixture("metadata_rich.html")
        assert result.image == "https://example.com/coffee.jpg"


class TestExtractDomain:
    def test_from_url(self):
        assert page("", "https://example.com/article").domain == "example.com"

    def test_canonical_link(self):
        result = page('<html><head><link rel="canonical" href="https://blog.example.com/post"></head></html>')
        assert result.domain == "blog.example.com"

    def test_fixture_domain(self):
        result = load_fixture("metadata_rich.html", "https://gastro.example.com/")
        assert result.domain == "gastro.example.com"


class TestExtractLanguage:
    def test_html_lang_attribute(self):
        result = page('<html lang="de"><head></head><body></body></html>')
        assert result.language == "de"

    def test_fixture_french(self):
        result = load_fixture("metadata_rich.html")
        assert result.language == "fr"

    def test_fixture_english(self):
        result = load_fixture("article_simple.html")
        assert result.language == "en"


class TestExtractSiteTitle:
    def test_og_site_name(self):
        result = page('<html><head><meta property="og:site_name" content="My Blog"></head></html>')
        assert result.site_title == "My Blog"

    def test_fixture_site_title(self):
        result = load_fixture("metadata_rich.html")
        assert result.site_title == "Gastronomie Magazine"


class TestExtractAll:
    def test_returns_all_fields(self):
        result = load_fixture("metadata_rich.html", "https://gastro.example.com/science-cafe")
        assert result.title == "La Science du Café"
        assert result.author == "Marie Dupont"
        assert "2024-06-01" in result.published
        assert result.language == "fr"
        assert result.domain == "gastro.example.com"
        assert result.site_title == "Gastronomie Magazine"
        assert result.image == "https://example.com/coffee.jpg"
