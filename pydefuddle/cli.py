import asyncio
import json
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

import click
import pyperclip
from rich.console import Console
from rich.markdown import Markdown as RichMarkdown

from pydefuddle.defuddle import defuddle_async
from pydefuddle.dom import parse_document
from pydefuddle.frontmatter import build_frontmatter
from pydefuddle.page import (
    BOT_USER_AGENT,
    FetchError,
    clean_markdown_content,
    extract_raw_markdown,
    fetch_page,
    initial_user_agent,
)
from pydefuddle.types import DefuddleResult
from pydefuddle.utils import count_words

# Stdout carries the page only, so that it can go to a pipe.
status = Console(stderr=True)

_OPTIONS = [
    click.option("--output", "-o", help="Write to this file."),
    click.option("--markdown", "--md", "-m", "markdown", is_flag=True, help="Return Markdown. This is the default."),
    click.option("--no-markdown", "--html", "html", is_flag=True, help="Return clean HTML instead of Markdown."),
    click.option("--json", "-j", "as_json", is_flag=True, help="Return JSON with the metadata and the content."),
    click.option("--frontmatter", "-f", is_flag=True, help="Put the metadata before the content, as YAML."),
    click.option("--property", "-p", "property_name", help="Return one property, for example title or domain."),
    click.option("--lang", "-l", help="Preferred language, for example en, fr or ja."),
    click.option("--user-agent", "-u", help="User-Agent header for the request."),
    click.option("--debug", is_flag=True, help="Show the removed elements."),
    click.option("--preview", is_flag=True, help="Render the Markdown in the terminal."),
    click.option("--no-clipboard", is_flag=True, help="Print to stdout instead of copying to the clipboard."),
]


def _with_options(command: Callable[..., None]) -> Callable[..., None]:
    for option in reversed(_OPTIONS):
        command = option(command)
    return command


@click.group()
@click.version_option(package_name="pydefuddle")
def cli():
    """pydefuddle — extract web content as clean Markdown."""


@cli.command()
@click.argument("url")
@_with_options
def fetch(url: str, **options: Any):
    """Fetch a URL and extract its content as Markdown."""
    _run(url if "://" in url else f"https://{url}", **options)


@cli.command()
@click.argument("source", required=False)
@_with_options
def parse(source: str | None, **options: Any):
    """Extract the content of a file, a URL or stdin as Markdown."""
    _run(source or "-", **options)


def _run(
    source: str,
    output: str | None,
    markdown: bool,
    html: bool,
    as_json: bool,
    frontmatter: bool,
    property_name: str | None,
    lang: str | None,
    user_agent: str | None,
    debug: bool,
    preview: bool,
    no_clipboard: bool,
) -> None:
    if html and markdown:
        raise click.UsageError("--markdown and --no-markdown exclude each other.")
    is_url = source.startswith(("http://", "https://"))
    try:
        result = asyncio.run(_extract(source, is_url, lang, user_agent, debug))
        text = _render(result, source if is_url else "", html, as_json, frontmatter, property_name)
    except (FetchError, OSError, UnicodeDecodeError, ValueError) as error:
        status.print(f"[red]Error:[/red] {error}", highlight=False)
        sys.exit(1)

    _print_status(result)
    if preview and not (html or as_json or property_name):
        Console().print(RichMarkdown(text))
    elif output:
        Path(output).write_text(text, encoding="utf-8")
        status.print(f"[green]Saved to {output}[/green]")
    elif no_clipboard or as_json or property_name:
        click.echo(text)
    else:
        try:
            pyperclip.copy(text)
            status.print("[green]Copied to clipboard.[/green]")
        except pyperclip.PyperclipException:
            status.print("[yellow]Could not copy to clipboard, so here is the text.[/yellow]")
            click.echo(text)


async def _extract(
    source: str, is_url: bool, language: str | None, user_agent: str | None, debug: bool
) -> DefuddleResult:
    if is_url:
        html = fetch_page(source, user_agent or initial_user_agent(source), language)
    elif source == "-":
        if sys.stdin.isatty():
            raise ValueError("No input. Give a file or a URL, or pipe HTML to stdin.")
        html = click.get_text_stream("stdin", encoding="utf-8").read()
    else:
        html = Path(source).read_text(encoding="utf-8")

    url = source if is_url else ""
    result = await defuddle_async(html, url=url, language=language, debug=debug)
    if is_url and result.word_count == 0 and not user_agent:
        result = await _extract_as_bot(url, language, debug) or result
    body = parse_document(f"<!DOCTYPE html><body>{result.content}").body
    if body is None or not body.text_content.strip():
        raise ValueError(f"No content could be extracted from {'stdin' if source == '-' else source}")
    return result


async def _extract_as_bot(url: str, language: str | None, debug: bool) -> DefuddleResult | None:
    """Some sites render their content on the server for bots only."""
    try:
        html = fetch_page(url, BOT_USER_AGENT, language)
    except FetchError:
        return None
    result = await defuddle_async(html, url=url, language=language, debug=debug)
    if raw := extract_raw_markdown(html):
        result.content = result.markdown = clean_markdown_content(raw)
        result.word_count = count_words(result.markdown)
    return result if raw or result.word_count else None


def _to_dict(result: DefuddleResult) -> dict[str, Any]:
    """The names and the order of upstream's JSON."""
    data = {
        "content": result.content,
        "title": result.title,
        "description": result.description,
        "domain": result.domain,
        "favicon": result.favicon,
        "image": result.image,
        "language": result.language,
        "metaTags": [asdict(tag) for tag in result.meta_tags],
        "parseTime": result.parse_time,
        "published": result.published,
        "author": result.author,
        "site": result.site_title,
        "schemaOrgData": result.schema_org_data,
        "wordCount": result.word_count,
        "contentMarkdown": result.markdown,
    }
    if result.variables:
        data["variables"] = result.variables
    if result.extractor_type:
        data["extractorType"] = result.extractor_type
    return data


def _render(
    result: DefuddleResult, url: str, html: bool, as_json: bool, frontmatter: bool, property_name: str | None
) -> str:
    if property_name:
        data = _to_dict(result)
        if property_name not in data:
            raise ValueError(f'Property "{property_name}" not found. Use one of: {", ".join(data)}')
        value = data[property_name]
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if as_json:
        return json.dumps(_to_dict(result), indent=2, ensure_ascii=False)
    content = result.content if html else result.markdown
    return build_frontmatter(result, url) + content if frontmatter else content


def _print_status(result: DefuddleResult) -> None:
    for entry in result.debug or []:
        status.print(f"  [dim]{entry.name}[/dim]: {entry.selector or entry.reason}", highlight=False)
    for error in result.errors:
        status.print(f"[yellow]Recovered from an error:[/yellow] {error}", highlight=False)
    if result.title:
        status.print(result.title, style="bold", markup=False, highlight=False)
    byline = " · ".join(part for part in (result.author, result.published) if part)
    status.print(
        f"{byline}\n" * bool(byline) + f"{result.word_count} words · {result.parse_time}ms",
        style="dim",
        markup=False,
        highlight=False,
    )
