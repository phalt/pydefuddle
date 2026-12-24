import json
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner, Result

from pydefuddle.cli import cli
from pydefuddle.page import BOT_USER_AGENT, FetchError

ARTICLE = Path(__file__).parent / "fixtures/article_simple.html"
URL = "https://example.com/article"


def run(*args: str, stdin: str | None = None) -> Result:
    return CliRunner().invoke(cli, args, input=stdin)


def test_prints_markdown():
    result = run("parse", str(ARTICLE), "--no-clipboard")
    assert result.exit_code == 0
    assert "Python" in result.stdout
    assert "words" not in result.stdout.splitlines()[-1]


def test_stdin():
    assert (
        run("parse", "-", "--no-clipboard", stdin=ARTICLE.read_text()).stdout
        == run("parse", str(ARTICLE), "--no-clipboard").stdout
    )


def test_writes_file(tmp_path: Path):
    out = tmp_path / "output.md"
    assert run("parse", str(ARTICLE), "--output", str(out)).exit_code == 0
    assert "Python" in out.read_text()


def test_json_and_property():
    data = json.loads(run("parse", str(ARTICLE), "--json").stdout)
    assert data["contentMarkdown"] and data["content"].startswith("<")
    assert run("parse", str(ARTICLE), "--property", "title").stdout.strip() == data["title"]
    assert run("parse", str(ARTICLE), "-p", "nope").exit_code == 1


@pytest.mark.parametrize(
    "args", [("parse", "missing.html"), ("parse", "-", "--no-clipboard"), ("parse", str(ARTICLE), "-m", "--html")]
)
def test_errors(args: tuple[str, ...]):
    result = run(*args, stdin="<html><body></body></html>")
    assert result.exit_code != 0
    assert "Error" in result.stderr


def test_fetch_copies_to_the_clipboard():
    with (
        patch("pydefuddle.cli.fetch_page", return_value=ARTICLE.read_text()),
        patch("pydefuddle.cli.pyperclip.copy") as copy,
    ):
        assert run("fetch", URL).exit_code == 0
    assert "Python" in copy.call_args[0][0]


def test_fetch_with_frontmatter():
    with patch("pydefuddle.cli.fetch_page", return_value=ARTICLE.read_text()):
        lines = run("fetch", URL, "-f", "--no-clipboard").stdout.splitlines()
    assert lines[0] == "---"
    assert f'source: "{URL}"' in lines


def test_fetch_retries_an_empty_page_as_a_bot():
    markdown = "# Title\n\n- one **bold**\n\t- two\n"
    pages = ["<html><body></body></html>", f"<html><body>{markdown}</body></html>"]
    with patch("pydefuddle.cli.fetch_page", side_effect=pages) as fetch_page:
        result = run("fetch", URL, "--no-clipboard")
    assert result.stdout == "- one **bold**\n\t- two\n"
    assert fetch_page.call_args[0][1] == BOT_USER_AGENT


def test_fetch_reports_errors():
    with patch("pydefuddle.cli.fetch_page", side_effect=FetchError("no route")):
        result = run("fetch", URL)
    assert result.exit_code == 1
    assert "no route" in result.stderr
