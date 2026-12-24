# Parity with upstream Defuddle

pydefuddle is a port of one exact release of [Defuddle](https://github.com/kepano/defuddle).
`parity/package.json` pins that release. For the same HTML and URL, pydefuddle must return the same
Markdown and metadata as that release returns under Node with jsdom.

## Results for Defuddle 0.19.13

| Check | Result |
| --- | --- |
| Markdown converter, on the cleaned HTML of upstream's 250 web pages | 250 of 250 are equal |
| Markdown, HTML and all metadata from the whole pipeline, on the same 250 web pages | 250 of 250 are equal |
| Output and network requests of the 26 site extractors, on 315 written cases | All are equal |
| LaTeX to MathML, on 12,400 formulas | All are equal |

"Equal" means equal character by character.

## How the tests work

| Test | Needs Node | What it compares |
| --- | --- | --- |
| `tests/parity/test_fixtures.py` | No | pydefuddle with the stored upstream output for upstream's 250 web pages |
| `tests/parity/test_extractors.py` | No | The site extractors with the stored upstream output, and the requests that both make |
| `tests/test_temml.py` | No | The MathML for 12,400 LaTeX formulas with stored upstream results |
| `tests/test_mathml_to_latex.py` | No | The MathML converter with 2,739 stored upstream results |
| `tests/parity/test_differential.py` | Yes | pydefuddle with upstream, which runs next to it, on random HTML |

The cases for the site extractors are in `tests/parity/extractors/`. `tests/parity/extractor_cases.py` explains how to add
one. The network responses in the cases are invented. **No test uses the live sites.** If a site changes its pages or its
API, an extractor can stop working here and in upstream while the tests still pass.

The differential test also compares dates, frontmatter and the CLI helpers. It gets the HTML for its pages from three sources.

- Random markup, written by `tests/parity/html_generator.py`.
- The raw web pages, given to the converter without cleaning.
- Fragments of the web pages, put in a new order, with some elements and attributes removed.

Each failure names its seed. To search further, choose another seed or more cases:

```bash
make parity-install
make parity PARITY_CASES=5000 PARITY_SEED=70000
```

`uv run pytest` skips the differential test if upstream is not installed.

## When the checks run

| When | What runs |
| --- | --- |
| `git commit` | ruff format and ruff check |
| `git push` | All tests |
| Push to any branch, and pull request | Job "Tests" runs lint and unit tests on Python 3.10 to 3.15 |
| | Job "Web pages" runs all 250 pages and all extractor cases, on Python 3.10 and 3.15 |
| | Job "Live upstream" runs 5,000 differential cases with a new seed. It also checks that the stored upstream data equals a fresh copy |
| Each Monday | A check for a new upstream release. It opens an issue that lists the tests that fail with that release |

`make install` installs the two git hooks.

## Move to a new upstream release

1. Run `make sync-upstream VERSION=0.20.0`. This installs the release. It then writes the constants, the
   MathML and temml tables, the web pages and the expected output again.
2. Run `uv run pytest` and `make parity`. Each failure is a change in upstream behavior.
3. Read the upstream diff at `https://github.com/kepano/defuddle/compare/<old>...<new>`. Port the
   changes. The table below shows where they belong.
4. Update the results in this file, and add an entry to `CHANGELOG.md`.

Do not edit these generated files:

- `pydefuddle/data/`
- `tests/parity/fixtures/` and `tests/parity/expected/`
- `tests/parity/mathml_cases.json` and `tests/parity/temml_cases.json`
- The `expected` values in `tests/parity/extractors/`

This table shows where each part of upstream belongs.

| Upstream | pydefuddle |
| --- | --- |
| `src/defuddle.ts` | `defuddle.py` |
| `src/markdown.ts` | `markdown.py` |
| `src/standardize.ts` | `standardize.py` |
| `src/metadata.ts` | `metadata.py` |
| `src/constants.ts` | `data/constants.json` (generated) and `constants.py` |
| `src/elements/`, `src/removals/`, `src/utils/` | `elements/`, `removals/`, `utils/` |
| `src/extractors/` | `extractors/` |
| `src/cli.ts`, `src/fetch.ts`, `src/frontmatter.ts` | `cli.py`, `page.py`, `frontmatter.py` |
| npm `temml` | `temml/` and `data/temml_tables.json` (generated) |
| npm `turndown` | `turndown.py` |
| npm `mathml-to-latex` | `mathml_to_latex.py` and `data/mathml_tables.json` (generated) |
| The browser DOM, regular expressions, URLs and dates | `dom/`, `_js.py`, `_url.py`, `_date.py` |

## Not ported

These parts of upstream need a browser window. Under Node they change nothing in the output.

- Media queries and computed styles.
- The click on YouTube's own transcript button.

## Differences on purpose

- **Network.** `Defuddle.parse()` and `defuddle()` make no requests. Upstream's `parse()` makes
  none either, but its `Defuddle()` function for Node makes them by default. Use `defuddle_async()` for that.
- **Errors.** Upstream shows its errors only with `debug`. pydefuddle always lists them in `result.errors`.
- **Gemini sources.** Upstream's Gemini extractor crashes under Node if the answer has sources, and upstream then uses the
  generic pipeline. pydefuddle returns the sources as footnotes, as upstream does in a browser.
- **CLI.** pydefuddle copies Markdown to the clipboard by default. Upstream prints HTML.
- **Tag names such as `<a@b.c>`.** Upstream's converter crashes on some of them, and returns "Partial
  conversion completed with errors". pydefuddle converts the page.
- **Text directly inside `<table>`.** Browsers move it before the table, and so does pydefuddle. jsdom moves
  it after the table.
- **`<select>` that contains other elements.** pydefuddle follows the current HTML standard. jsdom drops the
  elements.
- **Some invalid HTML.** pydefuddle uses `justhtml`, and jsdom uses `parse5`. They can build different trees from
  broken markup, such as `</dt>` while a nested `<dl>` is still open. The trees are equal for all 250 web pages.
