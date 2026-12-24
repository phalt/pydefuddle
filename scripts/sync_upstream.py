"""Move pydefuddle to an upstream Defuddle release, and regenerate everything derived from it.

    uv run python scripts/sync_upstream.py            regenerate for the pinned release
    uv run python scripts/sync_upstream.py 0.20.0     pin another release first
    uv run python scripts/sync_upstream.py latest

Needs Node, npm, git and network access. Afterwards run ``make test`` and ``make parity``. Each
failure is a behavior change to port.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests.parity import extractor_cases  # noqa: E402
from tests.parity.cases import EXPECTED, FIXTURES, page_url, upstream_metadata  # noqa: E402
from tests.parity.oracle import PARITY_DIR, Oracle  # noqa: E402

REPOSITORY = "https://github.com/kepano/defuddle"


def run(*command: str | Path, cwd: Path = PARITY_DIR) -> str:
    return subprocess.run(command, cwd=cwd, check=True, stdout=subprocess.PIPE, text=True).stdout


def install(version: str | None) -> str:
    if version:
        run("npm", "install", "--ignore-scripts", "--save-exact", f"defuddle@{version}")
    else:
        run("npm", "ci", "--ignore-scripts")
    package = json.loads((PARITY_DIR / "node_modules/defuddle/package.json").read_text())
    return package["version"]


def copy_fixtures(version: str) -> None:
    with tempfile.TemporaryDirectory() as directory:
        clone = Path(directory)
        run("git", "clone", "--quiet", "--depth=1", f"--branch={version}", REPOSITORY, clone)
        shutil.rmtree(FIXTURES, ignore_errors=True)
        FIXTURES.mkdir(parents=True)
        for page in sorted((clone / "tests/fixtures").glob("*.html")):
            shutil.copyfile(page, FIXTURES / page.name)
        shutil.copyfile(clone / "LICENSE", FIXTURES / "LICENSE")


def write_expected() -> int:
    shutil.rmtree(EXPECTED, ignore_errors=True)
    EXPECTED.mkdir(parents=True)
    pages = sorted(FIXTURES.glob("*.html"))
    with Oracle() as oracle:
        for page in pages:
            html = page.read_text(encoding="utf-8")
            result = oracle.parse(html, page_url(page.stem, html))
            metadata = upstream_metadata(result)
            target = EXPECTED / page.stem
            Path(f"{target}.json").write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", "utf-8")
            Path(f"{target}.html").write_text(result["content"], "utf-8")
            Path(f"{target}.md").write_text(result["contentMarkdown"], "utf-8")
    return len(pages)


def main() -> None:
    version = install(sys.argv[1] if len(sys.argv) > 1 else None)
    run("node", PARITY_DIR / "dump-constants.mjs")
    run("node", PARITY_DIR / "dump-mathml-tables.mjs")
    copy_fixtures(version)
    run("node", PARITY_DIR / "dump-mathml-cases.mjs")
    run("node", PARITY_DIR / "dump-temml-tables.mjs")
    run("node", PARITY_DIR / "dump-temml-cases.mjs")
    count = write_expected()
    with Oracle() as oracle:
        for site in sorted(path.stem for path in extractor_cases.CASES.glob("*.json")):
            extractor_cases.write_expected(oracle, site)
    print(f"Synced to defuddle {version}: {count} fixture pages.")


if __name__ == "__main__":
    main()
