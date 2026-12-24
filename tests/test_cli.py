from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest
from click.testing import CliRunner

from pydefuddle.cli import cli

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def runner():
    return CliRunner()


class TestParseCommand:
    def test_parse_file_prints_markdown(self, runner):
        fixture = str(FIXTURES / "article_simple.html")
        result = runner.invoke(cli, ["parse", fixture, "--no-clipboard"])
        assert result.exit_code == 0
        assert "Python" in result.output

    def test_parse_file_writes_output(self, runner, tmp_path):
        fixture = str(FIXTURES / "article_simple.html")
        out = str(tmp_path / "output.md")
        result = runner.invoke(cli, ["parse", fixture, "--output", out])
        assert result.exit_code == 0
        assert Path(out).exists()
        content = Path(out).read_text()
        assert "Python" in content

    def test_parse_nonexistent_file(self, runner):
        result = runner.invoke(cli, ["parse", "nonexistent.html"])
        assert result.exit_code != 0


class TestFetchCommand:
    def test_fetch_success(self, runner):
        mock_response = MagicMock()
        mock_response.text = (FIXTURES / "article_simple.html").read_text()
        mock_response.raise_for_status = MagicMock()

        with patch("pydefuddle.cli.httpx.get", return_value=mock_response):
            with patch("pydefuddle.cli.pyperclip.copy") as mock_copy:
                result = runner.invoke(cli, ["fetch", "https://example.com/article"])
                assert result.exit_code == 0
                assert mock_copy.called

    def test_fetch_no_clipboard(self, runner):
        mock_response = MagicMock()
        mock_response.text = (FIXTURES / "article_simple.html").read_text()
        mock_response.raise_for_status = MagicMock()

        with patch("pydefuddle.cli.httpx.get", return_value=mock_response):
            result = runner.invoke(cli, ["fetch", "https://example.com", "--no-clipboard"])
            assert result.exit_code == 0
            assert "Python" in result.output

    def test_fetch_writes_output_file(self, runner, tmp_path):
        mock_response = MagicMock()
        mock_response.text = (FIXTURES / "article_simple.html").read_text()
        mock_response.raise_for_status = MagicMock()
        out = str(tmp_path / "out.md")

        with patch("pydefuddle.cli.httpx.get", return_value=mock_response):
            result = runner.invoke(cli, ["fetch", "https://example.com", "--output", out])
            assert result.exit_code == 0
            assert Path(out).exists()

    def test_fetch_http_error(self, runner):
        import httpx

        with patch("pydefuddle.cli.httpx.get", side_effect=httpx.HTTPError("Connection failed")):
            result = runner.invoke(cli, ["fetch", "https://example.com"])
            assert result.exit_code == 1


def test_fetch_reports_http_errors(runner):
    with patch("pydefuddle.cli.httpx.get", side_effect=httpx.ConnectError("no route")):
        result = runner.invoke(cli, ["fetch", "https://example.com"])
    assert result.exit_code == 1
    assert "no route" in result.stderr
