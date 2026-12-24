import sys

import click
import httpx
import pyperclip
from rich.console import Console
from rich.markdown import Markdown as RichMarkdown

from pydefuddle import defuddle

console = Console()
error_console = Console(stderr=True)


@click.group()
def cli():
    """pydefuddle — extract web content as clean Markdown."""
    pass


@cli.command()
@click.argument("url")
@click.option("--no-clipboard", is_flag=True, default=False, help="Print to stdout instead of copying to clipboard.")
@click.option("--output", "-o", default=None, help="Write markdown to this file path.")
@click.option("--no-markdown", is_flag=True, default=False, help="Return clean HTML instead of Markdown.")
@click.option("--debug", is_flag=True, default=False, help="Show debug removal info.")
@click.option("--preview", is_flag=True, default=False, help="Render a rich preview in the terminal.")
def fetch(url: str, no_clipboard: bool, output: str | None, no_markdown: bool, debug: bool, preview: bool):
    """Fetch a URL and extract its content as Markdown."""
    console.print(f"[dim]Fetching {url}...[/dim]")

    try:
        response = httpx.get(
            url,
            follow_redirects=True,
            timeout=30,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; pydefuddle/0.1)",
            },
        )
        response.raise_for_status()
    except httpx.HTTPError as e:
        error_console.print(f"[red]Error fetching URL:[/red] {e}")
        sys.exit(1)

    html = response.text
    result = defuddle(html, url=url, markdown=not no_markdown, debug=debug)

    if debug and result.debug:
        console.print("\n[bold]Debug removals:[/bold]")
        for entry in result.debug:
            console.print(f"  [dim]{entry.name}[/dim] ({entry.count}x): {entry.selector}")

    output_text = result.content if no_markdown else result.markdown

    if result.title:
        console.print(f"\n[bold]{result.title}[/bold]")
    if result.author:
        console.print(f"[dim]By {result.author}[/dim]")
    if result.published:
        console.print(f"[dim]{result.published}[/dim]")
    console.print(f"[dim]{result.word_count} words · {result.parse_time}ms[/dim]\n")

    if preview and not no_markdown:
        console.print(RichMarkdown(output_text))
        return

    if output:
        with open(output, "w", encoding="utf-8") as f:
            f.write(output_text)
        console.print(f"[green]Saved to {output}[/green]")
        return

    if no_clipboard:
        click.echo(output_text)
        return

    try:
        pyperclip.copy(output_text)
        console.print("[green]Copied to clipboard.[/green]")
    except Exception:
        console.print("[yellow]Could not copy to clipboard — printing instead.[/yellow]")
        click.echo(output_text)


@cli.command()
@click.argument("file", type=click.Path(exists=True))
@click.option("--output", "-o", default=None, help="Write markdown to this file path.")
@click.option("--no-clipboard", is_flag=True, default=False)
@click.option("--preview", is_flag=True, default=False)
def parse(file: str, output: str | None, no_clipboard: bool, preview: bool):
    """Parse a local HTML file and extract its content as Markdown."""
    with open(file, encoding="utf-8") as f:
        html = f.read()

    result = defuddle(html)
    output_text = result.markdown

    if preview:
        console.print(RichMarkdown(output_text))
        return

    if output:
        with open(output, "w", encoding="utf-8") as f:
            f.write(output_text)
        console.print(f"[green]Saved to {output}[/green]")
        return

    if no_clipboard:
        click.echo(output_text)
        return

    try:
        pyperclip.copy(output_text)
        console.print("[green]Copied to clipboard.[/green]")
    except Exception:
        click.echo(output_text)
