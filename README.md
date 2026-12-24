# pydefuddle

Extract the main content of a web page as clean Markdown, with its metadata.

pydefuddle is a Python port of [Defuddle](https://github.com/kepano/defuddle). It follows Defuddle 0.19.13 and gives the
same Markdown, character by character, on all 232 of upstream's test pages that do not need a site extractor. See
[docs/parity.md](docs/parity.md) for the results, the known gaps and the way to update.

## Features

- **Content extraction.** Finds the article. Removes ads, navigation, sidebars, cookie notices and other clutter.
- **Metadata.** Title, author, date, description, image, favicon, domain, language and site name.
- **Markdown.** Tables, code blocks with their language, footnotes, callouts, figures, and embedded videos and posts.
- **Math.** Converts MathML, KaTeX and MathJax to LaTeX.
- **Images.** Resolves lazy images, uses the largest `srcset` source and removes tracking pixels.
- **CLI.** Fetches a URL and copies its Markdown to the clipboard.
- **Pure Python.** There is no Node and no compiled extension.

Site extractors, for example for Hacker News, Reddit, X and GitHub, are not ported. pydefuddle uses the generic pipeline
on those sites.

## Installation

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
| `debug` | bool | `False` | List each removed element in `result.debug` |

### `Defuddle` class

```python
from pydefuddle import Defuddle, DefuddleOptions

opts = DefuddleOptions(markdown=True, debug=True, content_selector="article")
result = Defuddle(html, url="https://example.com", options=opts).parse()

for removal in result.debug:
    print(removal.name, removal.selector, removal.reason, removal.text)
```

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
result.debug         # list[DebugRemoval] | None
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
```

### Parse a local file

```bash
pydefuddle parse page.html --no-clipboard
pydefuddle parse page.html --output article.md
```

## Development

```bash
git clone https://github.com/phalt/pydefuddle
cd pydefuddle
make install         # install dependencies and git hooks
make test            # run tests with coverage
make format          # format and lint
make parity-install  # install upstream Defuddle, needs Node
make parity          # compare with upstream on random HTML
```

The hooks run ruff on commit and all tests on push. [docs/parity.md](docs/parity.md) explains the parity tests and how to
move to a new upstream release.

## Credits

Based on [Defuddle](https://github.com/kepano/defuddle) by Steph Ango ([@kepano](https://github.com/kepano)), which is the JavaScript original powering [Obsidian Web Clipper](https://obsidian.md/clipper).

## License

MIT. [THIRD_PARTY_LICENSES](THIRD_PARTY_LICENSES) lists the projects that this code is ported from.
