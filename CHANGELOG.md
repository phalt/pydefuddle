# Change log

## 0.2.0

pydefuddle is now a direct port of Defuddle 0.19.13, tested against that release. See
[docs/parity.md](https://github.com/phalt/pydefuddle/blob/main/docs/parity.md).

### Changed

- The converter, content selection, removals, standardization and metadata all follow upstream. The Markdown of
  most pages changes.
- The title keeps text such as "| Site Name" when the page does not name the site, as upstream does.
- `justhtml` and `idna` replace `beautifulsoup4`, `lxml` and `markdownify`.
- A step that fails no longer raises. pydefuddle records the error in `result.errors` and continues, as upstream does.
- The CLI prints errors and a summary of the page to stderr.
- The CLI refuses web pages over 5 MB.

### Added

- Support for Python 3.14 and 3.15.
- All 26 of upstream's site extractors. `defuddle_async` and `Defuddle.parse_async` also make the network requests that
  some of them need. `defuddle` makes none.
- MathML in `result.content` for formulas that the page gives as LaTeX. A port of the npm package temml renders it.
- Options `include_replies`, `language`, `use_async`, `fetch` and `profile`.
- Result fields `extractor_type`, `variables`, `schema_org_data`, `meta_tags`, `errors`, `content_selector` and
  `profile`.
- CLI options `--json`, `--frontmatter`, `--property`, `--lang`, `--user-agent` and `--markdown`. `parse` also reads a
  URL or stdin.
- `html_to_markdown`, which converts HTML without extraction.
- Options `remove_exact_selectors`, `remove_partial_selectors`, `remove_content_patterns`, `remove_images`
  and `standardize`.
- `reason` and `text` on `DebugRemoval`. Each entry now describes one removed element.
- Conversion of MathML, KaTeX and MathJax to LaTeX.
- Callouts, footnotes, and embedded videos and posts in the Markdown.

### Fixed

- Elements with a class such as `overflow-hidden`, or a style such as `opacity: 0.5`, were removed as hidden.
- The article was removed when its container had a class that looked like clutter.
- Pages with some code block markup raised `AttributeError`.
- `pydefuddle fetch` raised `TypeError` instead of showing a failed request.

## 0.1.0

The first release.
