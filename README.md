# pydefuddle

Extract the main content of a web page as clean Markdown, with its metadata.

pydefuddle is a Python port of [Defuddle](https://github.com/kepano/defuddle). It follows Defuddle 0.19.13 and gives the
same Markdown, HTML and metadata, character by character, on all 250 of Defuddle's own test pages.
[docs/parity.md](https://github.com/phalt/pydefuddle/blob/main/docs/parity.md) has the results, the differences and the steps to update.

## Features

- **Content extraction.** Finds the article. Removes ads, navigation, sidebars, cookie notices and other clutter.
- **Metadata.** Title, author, date, description, image, favicon, domain, language and site name.
- **Markdown.** Tables, code blocks with their language, footnotes, callouts, figures, and embedded videos and posts.
- **Math.** Converts MathML, KaTeX and MathJax to LaTeX, and renders LaTeX as MathML in the HTML.
- **Site extractors.** 26 extractors read the page structure of specific sites, such as YouTube, Reddit, X, GitHub,
  Hacker News, Substack, Wikipedia and ChatGPT.
- **Images.** Resolves lazy images, uses the largest `srcset` source and removes tracking pixels.
- **CLI.** Fetches a URL and copies its Markdown to the clipboard.
- **Pure Python.** Needs no Node and no compiled extension.

## Installation

pydefuddle needs Python 3.10 or later, and CI tests it on 3.10 to 3.15.

```bash
pip install pydefuddle
```

Or with [uv](https://docs.astral.sh/uv/):

```bash
uv add pydefuddle
```

## Python API

```python
from pydefuddle import defuddle

with open("page.html") as f:
    html = f.read()

result = defuddle(html, url="https://example.com/article")

print(result.title)      # "How Python Works"
print(result.author)     # "Jane Smith"
print(result.published)  # "2024-03-15"
print(result.markdown)   # Clean Markdown string
```

### `defuddle(html, url="", **options)`

| Option | Type | Default | Description |
| --- | --- | --- | --- |
| `markdown` | bool | `True` | Convert to Markdown. `False` gives clean HTML only |
| `content_selector` | str | `None` | CSS selector of the main content. Turns off content detection |
| `remove_exact_selectors` | bool | `True` | Remove elements that match known clutter selectors |
| `remove_partial_selectors` | bool | `True` | Remove elements with a class or id that looks like clutter |
| `remove_hidden_elements` | bool | `True` | Remove elements hidden with CSS |
| `remove_low_scoring` | bool | `True` | Remove blocks with a low content score |
| `remove_small_images` | bool | `True` | Remove tracking pixels and very small images |
| `remove_content_patterns` | bool | `True` | Remove bylines, read times, related posts and similar text |
| `remove_images` | bool | `False` | Remove all images |
| `standardize` | bool | `True` | Clean footnotes, code blocks, headings and other elements |
| `include_replies` | bool or `"extractors"` | `"extractors"` | Keep comments and replies. `"extractors"` keeps them on pages that a site extractor handles |
| `language` | str | `None` | Preferred language, for example for a transcript |
| `use_async` | bool | `True` | Let `parse_async()` make network requests |
| `fetch` | async function | `None` | Replaces the HTTP client for those requests. See `pydefuddle.fetch.Fetch` |
| `debug` | bool | `False` | List each removed element in `result.debug` |
| `profile` | bool | `False` | Give the time of each step, in milliseconds, in `result.profile` |

### `await defuddle_async(html, url="", **options)`

`defuddle()` never uses the network. `defuddle_async()` takes the same options, and some site extractors then request
content that is not in the HTML:

- Transcripts from YouTube and Bilibili
- Comments from Reddit
- Posts from X
- Pages of the C2 wiki

The requests go to those sites. For X, pydefuddle first sends the address of the post to `api.fxtwitter.com`, which X does
not run. Use `use_async=False` to stop all of these requests.

```python
import asyncio
from pydefuddle import defuddle_async

result = asyncio.run(defuddle_async(html, url="https://www.youtube.com/watch?v=..."))
print(result.variables["transcript"])
```

### `Defuddle` class

```python
from pydefuddle import Defuddle, DefuddleOptions

opts = DefuddleOptions(markdown=True, debug=True, content_selector="article")
result = Defuddle(html, url="https://example.com", options=opts).parse()

for removal in result.debug:
    print(removal.name, removal.selector, removal.reason, removal.text)
```

`Defuddle` has two more methods. `await parse_async()` does the work of `defuddle_async()`.
`await fetch_async_variables()` gets only the extra variables, such as a transcript.

### `html_to_markdown(html)`

Converts HTML to Markdown without extraction.

### `DefuddleResult` fields

| Field | Type | Description |
| --- | --- | --- |
| `content` | str | Clean HTML |
| `markdown` | str | Markdown. Empty if `markdown=False` |
| `title` | str | |
| `author` | str | |
| `published` | str | The date and time as the page gives them, usually in ISO format |
| `description` | str | |
| `image` | str | URL |
| `favicon` | str | URL |
| `domain` | str | |
| `language` | str | BCP 47 code, for example `en` |
| `site_title` | str | |
| `word_count` | int | |
| `parse_time` | float | Milliseconds |
| `extractor_type` | str | The site extractor, for example `youtube`. Empty if no site extractor ran |
| `variables` | dict[str, str] | Extra values from the site extractor, for example `transcript` |
| `schema_org_data` | JSON value | The JSON-LD data of the page |
| `meta_tags` | list[MetaTagItem] | |
| `errors` | list[str] | The steps that failed. pydefuddle skipped them and continued |
| `debug` | list[DebugRemoval] or None | The removed elements, if `debug=True` |
| `content_selector` | str | CSS selector of the main content, if `debug=True` |
| `profile` | dict[str, float] or None | The time of each step in milliseconds, if `profile=True` |

## CLI

### Fetch a URL and copy its Markdown

```bash
pydefuddle fetch https://example.com/some-article
```

pydefuddle copies the Markdown to your clipboard.

### Options

```bash
pydefuddle fetch <url> --no-clipboard   # print to stdout instead
pydefuddle fetch <url> --output out.md  # write to file
pydefuddle fetch <url> --preview        # render in terminal with rich
pydefuddle fetch <url> --debug          # show removal steps
pydefuddle fetch <url> --no-markdown    # return clean HTML instead
pydefuddle fetch <url> --json           # JSON with the metadata and the content
pydefuddle fetch <url> --frontmatter    # put the metadata before the content, as YAML
pydefuddle fetch <url> --property title # print one property
pydefuddle fetch <url> --lang fr        # preferred language
pydefuddle fetch <url> --user-agent UA  # send this User-Agent
```

The CLI prints errors and a summary of the page to stderr. `fetch` uses the proxy in `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`.

### Parse a local file, a URL or stdin

```bash
pydefuddle parse page.html --no-clipboard
pydefuddle parse page.html --output article.md
curl -s https://example.com | pydefuddle parse - --json
```

## Development

```bash
git clone https://github.com/phalt/pydefuddle
cd pydefuddle
make install         # install dependencies and git hooks
make test            # run tests with coverage
make format          # format and lint
make pages           # compare every stored web page with upstream's output
make parity-install  # install upstream Defuddle, needs Node
make parity          # compare with upstream on random HTML
```

The hooks run ruff on commit and all tests on push. [docs/parity.md](https://github.com/phalt/pydefuddle/blob/main/docs/parity.md) explains the parity tests and how to
move to a new upstream release. [PUBLISHING.md](https://github.com/phalt/pydefuddle/blob/main/PUBLISHING.md) is the
[rundot](https://github.com/phalt/rundot) runbook that releases pydefuddle.

## Credits

Based on [Defuddle](https://github.com/kepano/defuddle) by Steph Ango ([@kepano](https://github.com/kepano)).
Defuddle is the JavaScript library that [Obsidian Web Clipper](https://obsidian.md/clipper) uses.

## License

MIT. [THIRD_PARTY_LICENSES](https://github.com/phalt/pydefuddle/blob/main/THIRD_PARTY_LICENSES) lists the projects that this code is ported from.
