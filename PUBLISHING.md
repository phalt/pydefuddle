---
title: Release pydefuddle
description: Release a new version of pydefuddle to GitHub and PyPI.
output_path: logs/release-<VERSION>.md
inputs:
  - name: VERSION
    description: The version to release, e.g. 0.2.0
    pattern: '^\d+\.\d+\.\d+$'
  - name: UV_PUBLISH_TOKEN
    description: PyPI API token for pydefuddle
    secret: true
---

# 🧹 Releasing pydefuddle

pydefuddle is released with [rundot](https://github.com/phalt/rundot), which runs this runbook:

```sh
uv tool install rundot
rundot check PUBLISHING.md
rundot PUBLISHING.md --dry
rundot PUBLISHING.md
```

You can also do the steps by hand. Each step gives its commands in the order they run.

Before you start, make sure that `CHANGELOG.md` has a `## <version>` section for the release at the top. You can commit it
first, or leave it uncommitted to go in with the version commit.

Each run is recorded in `logs/release-<version>.md`. Git ignores that folder.

## Check before releasing

Release from an up-to-date `main`. Only the changelog can have changes that are not committed. The version must not have
a tag yet.

```sh run
git switch main
git pull origin main
git fetch --tags

if [ -n "$(git status --porcelain -- . ':!CHANGELOG.md')" ]; then
  echo "Commit or stash these changes first:"
  git status --short
  exit 1
fi
if git rev-parse --quiet --verify "refs/tags/<VERSION>" > /dev/null; then
  echo "Tag <VERSION> already exists"
  exit 1
fi
if ! grep -qx "## <VERSION>" CHANGELOG.md; then
  echo "CHANGELOG.md has no '## <VERSION>' section"
  exit 1
fi
```

## Run the checks

These are the lint checks and all the tests, with the 250 web pages from upstream.

```sh run
make check
uv run pytest -q
```

CI also compares random pages with the real Defuddle, which needs Node.

```confirm
The CI run for the last commit on main must be green:
https://github.com/phalt/pydefuddle/actions/workflows/ci.yml?query=branch%3Amain
```

## Update the version

`pyproject.toml` has the only copy of the version. `uv version` sets it and updates `uv.lock`.

```sh run
uv version <VERSION>
uv run pydefuddle --version
```

## Commit and push

The `main-protection` ruleset needs signed commits, so the commit is signed. The push goes directly to `main` with your
admin bypass.

If the version and changelog are already committed, there is nothing to commit. That is true when you run a failed
release again after this step. If `make install` installed the git hooks, each push runs all the tests again.

```sh run
if git diff --quiet HEAD; then
  echo "Nothing to commit"
else
  git commit -S -am "version <VERSION>"
fi
git push origin main
```

## Tag the release

A tag from a run that stopped after this step has to be deleted before you run the release again.

```sh run
git tag <VERSION>
git push origin <VERSION>
```

## Create the GitHub release

These are the release notes, from `CHANGELOG.md`:

```python run
import os
import re
from pathlib import Path

version = re.escape(os.environ["VERSION"])
changelog = Path("CHANGELOG.md").read_text()
notes = re.search(rf"^## {version}\n(.*?)(?=^## |\Z)", changelog, re.MULTILINE | re.DOTALL)
print(notes.group(1).strip())
```

```confirm
Create a release on GitHub from tag <VERSION>:
https://github.com/phalt/pydefuddle/releases/new?tag=<VERSION>

Paste in the release notes above, and mark it as the latest release.
```

## Release to PyPI

`uv publish` uploads all files in `dist/`, so delete the folder first.

```sh run
rm -rf dist
# uv publish reads the token from $UV_PUBLISH_TOKEN.
make release
```
