# Changelog

## Unreleased

pydefuddle is now a direct port of Defuddle 0.19.13, tested against that release. See
[docs/parity.md](docs/parity.md).

### Changed

- The converter, content selection, removals, standardization and metadata all follow upstream. The Markdown of
  most pages changes.
- The title keeps text such as "| Site Name" when the page does not name the site, as upstream does.
- `justhtml` and `idna` replace `beautifulsoup4`, `lxml` and `markdownify`.

### Added

- `html_to_markdown`, which converts HTML without extraction.
- Options `remove_exact_selectors`, `remove_partial_selectors`, `remove_content_patterns`, `remove_images`
  and `standardize`.
- `reason` and `text` on `DebugRemoval`. Each entry now describes one removed element.
- MathML, KaTeX and MathJax to LaTeX, callouts, footnotes, and embedded videos and posts.

### Fixed

- Elements with a class such as `overflow-hidden`, or a style such as `opacity: 0.5`, were removed as hidden.
- The article was removed when its container had a class that looked like clutter.
- Pages with some code block markup raised `AttributeError`.
- `pydefuddle fetch` raised `TypeError` instead of showing a failed request.
