# pydefuddle

Extract the main content of a web page as clean Markdown, with its metadata.

pydefuddle is a Python port of [Defuddle](https://github.com/kepano/defuddle). It follows Defuddle 0.19.13 and gives the
same Markdown, HTML and metadata, character by character, on all 250 of upstream's test pages. See
[docs/parity.md](docs/parity.md) for the results, the differences and the way to update.

## Features

- **Content extraction.** Finds the article. Removes ads, navigation, sidebars, cookie notices and other clutter.
- **Metadata.** Title, author, date, description, image, favicon, domain, language and site name.
- **Markdown.** Tables, code blocks with their language, footnotes, callouts, figures, and embedded videos and posts.
- **Math.** Converts MathML, KaTeX and MathJax to LaTeX, and renders LaTeX as MathML in the HTML.
- **Site extractors.** Special support for 26 kinds of page, such as YouTube, Reddit, X, GitHub, Hacker News, Substack,
  Wikipedia and ChatGPT.
- **Images.** Resolves lazy images, uses the largest `srcset` source and removes tracking pixels.
- **CLI.** Fetches a URL and copies its Markdown to the clipboard.
- **Pure Python.** There is no Node and no compiled extension.

## Installation

pydefuddle needs Python 3.10 or later, and is tested on 3.10 to 3.15.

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

`defuddle()` never uses the network. `defuddle_async()` takes the same options, and lets some site extractors get content
that is not in the HTML: transcripts from YouTube and Bilibili, comments from Reddit, posts from X, and pages of the C2
wiki. The requests go to those sites, and for X to a public API that is not run by X. Use `use_async=False` to stop them.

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

`Defuddle` also has `parse_async()`, and `fetch_async_variables()`, which gets only the extra variables such as a
transcript.

### `html_to_markdown(html)`

Converts HTML to Markdown without extraction.

### `DefuddleResult` fields

```python
result.content       # str  — clean HTML
result.markdown      # str  — Markdown (empty if markdown=False)
result.title         # str
result.author        # str
result.published     # str  — ISO date / datetime string
result.description   # str
result.image         # str  — URL
result.favicon       # str  — URL
result.domain        # str
result.language      # str  — BCP 47 (e.g. "en", "fr")
result.site_title    # str
result.word_count    # int
result.parse_time    # float — milliseconds
result.extractor_type  # str  — site extractor, e.g. "youtube", or ""
result.variables     # dict[str, str] — extra values from the site extractor
result.schema_org_data  # the page's JSON-LD data
result.meta_tags     # list[MetaTagItem]
result.errors        # list[str] — steps that failed and were skipped
result.debug         # list[DebugRemoval] | None
result.content_selector  # str  — the main content, if debug=True
result.profile       # dict[str, float] | None
```

## CLI

### Fetch a URL → clipboard

```bash
pydefuddle fetch https://example.com/some-article
```

The Markdown is copied to your clipboard automatically.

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

Text about the page and errors go to stderr. `fetch` uses the proxy in `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`.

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

The hooks run ruff on commit and all tests on push. [docs/parity.md](docs/parity.md) explains the parity tests and how to
move to a new upstream release.

## Credits

Based on [Defuddle](https://github.com/kepano/defuddle) by Steph Ango ([@kepano](https://github.com/kepano)), which is the JavaScript original powering [Obsidian Web Clipper](https://obsidian.md/clipper).

## License

MIT. [THIRD_PARTY_LICENSES](THIRD_PARTY_LICENSES) lists the projects that this code is ported from.
