# Parity with upstream Defuddle

pydefuddle is a port of one exact release of [Defuddle](https://github.com/kepano/defuddle).
`parity/package.json` pins that release. For the same HTML and URL, pydefuddle must return the same
Markdown and metadata as that release returns under Node with jsdom.

## Results for Defuddle 0.19.13

| Check | Result |
| --- | --- |
| Markdown converter, on the cleaned HTML of upstream's 250 fixture pages | 250 of 250 are equal |
| Whole pipeline, on the 232 fixture pages without a site extractor | 232 of 232 are equal |
| Whole pipeline, on the 18 fixture pages with a site extractor | 2 of 18 are equal |
| Metadata, on the 232 pages | All fields are equal, except the word count of 6 pages |

"Equal" means equal character by character.

## How the tests work

| Test | Needs Node | What it compares |
| --- | --- | --- |
| `tests/parity/test_fixtures.py` | No | pydefuddle with the stored upstream output for the fixture pages |
| `tests/test_mathml_to_latex.py` | No | The MathML converter with 2,739 stored upstream results |
| `tests/parity/test_differential.py` | Yes | pydefuddle with upstream, which runs next to it, on random HTML |

The differential test uses three sources of HTML.

- Random markup, written by `tests/parity/html_generator.py`.
- The raw fixture pages, given to the converter without cleaning.
- Fragments of real fixture pages, put in a new order, with some elements and attributes removed.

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
| Pull request, and push to `main` | All tests on Python 3.10 to 3.13. 5,000 differential cases with a new seed. A check that the stored upstream data equals a fresh copy |
| Each Monday | A check for a new upstream release. It opens an issue that lists the tests that fail with that release |

`make install` installs the two git hooks.

## Move to a new upstream release

1. Run `make sync-upstream VERSION=0.20.0`. This installs the release and writes all generated data
   again: the constants, the MathML tables, the fixture pages and the expected output.
2. Run `uv run pytest` and `make parity`. Each failure is a change in upstream behavior.
3. Read the upstream diff at `https://github.com/kepano/defuddle/compare/<old>...<new>`. Port the
   changes. The module table below shows where they belong.
4. Update the results in this file, and add an entry to `CHANGELOG.md`.

Do not edit generated files: `pydefuddle/data/`, `tests/parity/fixtures/`, `tests/parity/expected/` and
`tests/parity/mathml_cases.json`.

| Upstream | pydefuddle |
| --- | --- |
| `src/defuddle.ts` | `defuddle.py` |
| `src/markdown.ts` | `markdown.py` |
| `src/standardize.ts` | `standardize.py` |
| `src/metadata.ts` | `metadata.py` |
| `src/constants.ts` | `data/constants.json` (generated) and `constants.py` |
| `src/elements/`, `src/removals/`, `src/utils/` | `elements/`, `removals/`, `utils/` |
| npm `turndown` | `turndown.py` |
| npm `mathml-to-latex` | `mathml_to_latex.py` and `data/mathml_tables.json` (generated) |
| The browser DOM, regular expressions and URLs | `dom/`, `_js.py`, `_url.py` |

## Known gaps

The first two gaps are strict expected failures in `test_fixtures.py`. If a page starts to match, the test
fails until you remove the page from the list.

- **Site extractors are not ported.** Upstream has special code for sites such as Hacker News, Reddit, X,
  GitHub, Substack and ChatGPT. pydefuddle uses the generic pipeline there. This affects 16 fixture pages.
- **LaTeX is not rendered to MathML.** Upstream uses the npm package temml for this. The HTML in
  `result.content` therefore has LaTeX text inside `<math>`. The word count can differ. The Markdown
  differs only in rare cases:
  - `f'` in `data-latex` gives `$f'$`. Upstream gives `$f^{'}$`.
  - Spaces can differ around a formula that touches another formula, or that starts or ends with a space.
  - pydefuddle keeps a formula that renders to nothing, such as `\;`. Upstream drops it.
- **There are no network requests.** Upstream can fetch some sites through other services. pydefuddle
  reads only the HTML that you give it.

## Differences on purpose

- **Errors.** If a cleaning step fails, upstream logs the error and returns the uncleaned page. pydefuddle
  raises the error.
- **Tag names such as `<a@b.c>`.** Upstream's converter crashes on some of them, and returns "Partial
  conversion completed with errors". pydefuddle converts the page.
- **Text directly inside `<table>`.** Browsers move it before the table, and so does pydefuddle. jsdom moves
  it after the table.
- **`<select>` that contains other elements.** pydefuddle follows the current HTML standard. jsdom drops the
  elements.
- **Some invalid HTML.** pydefuddle uses `justhtml`, and jsdom uses `parse5`. They can build different trees from
  broken markup, such as `</dt>` while a nested `<dl>` is still open. The trees are equal for all 250 fixture pages.
