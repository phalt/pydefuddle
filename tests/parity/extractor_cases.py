"""Inputs for site extractors, with the output of the pinned upstream release.

Each file ``extractors/<site>.json`` is a list of cases. Write ``name``, ``url`` and ``html``, and if needed
``options`` (upstream's names) and ``responses`` (canned network responses, see parity/oracle.mjs). Then run
``uv run python -m tests.parity.extractor_cases <site>`` to fill in ``expected`` from upstream.
"""

import asyncio
import json
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydefuddle import Defuddle, DefuddleOptions
from pydefuddle.fetch import Response
from tests.parity.cases import our_metadata, upstream_metadata
from tests.parity.oracle import Oracle

CASES = Path(__file__).parent / "extractors"


def load(site: str) -> list[dict[str, Any]]:
    return json.loads((CASES / f"{site}.json").read_text("utf-8"))


def expected(oracle: Oracle, case: dict[str, Any]) -> dict[str, Any]:
    result = oracle.request(
        "parse", **{key: case[key] for key in ("html", "url", "options", "responses") if key in case}
    )
    return {**upstream_metadata(result), **{key: result[key] for key in ("content", "contentMarkdown", "requests")}}


def actual(case: dict[str, Any]) -> dict[str, Any]:
    requests: list[dict[str, Any]] = []

    async def fetch(
        url: str,
        *,
        method: str = "GET",
        headers: Mapping[str, str] | None = None,
        body: str | None = None,
        timeout: float | None = None,
    ) -> Response:
        names = {key.lower(): value for key, value in (headers or {}).items()}
        requests.append({"url": url, "method": method, "headers": names, "body": body})
        for response in case.get("responses", []):
            if response["match"] in url or response["match"] in (body or ""):
                return Response(response.get("status", 200), response["body"], response.get("url", url))
        raise OSError("no network access")

    options = {re.sub(r"[A-Z]", lambda m: "_" + m[0].lower(), k): v for k, v in case.get("options", {}).items()}
    result = asyncio.run(
        Defuddle(case["html"], url=case["url"], options=DefuddleOptions(fetch=fetch, **options)).parse_async()
    )
    return {
        **our_metadata(result),
        "content": result.content,
        "contentMarkdown": result.markdown,
        "requests": requests,
    }


def write_expected(oracle: Oracle, site: str) -> None:
    cases = load(site)
    for case in cases:
        case["expected"] = expected(oracle, case)
    (CASES / f"{site}.json").write_text(json.dumps(cases, indent=1, ensure_ascii=False) + "\n", "utf-8")


if __name__ == "__main__":
    with Oracle() as shared:
        for name in sys.argv[1:] or sorted(path.stem for path in CASES.glob("*.json")):
            write_expected(shared, name)
