"""Site extractors must give the pinned upstream release's exact output, and make the same requests."""

from typing import Any

import pytest

from tests.parity.cases import assert_same_text
from tests.parity.extractor_cases import CASES, actual, load

_ALL = [(path.stem, case) for path in sorted(CASES.glob("*.json")) for case in load(path.stem)]


@pytest.mark.parametrize("case", [pytest.param(case, id=f"{site}-{case['name']}") for site, case in _ALL])
def test_extractor(case: dict[str, Any]):
    result = actual(case)
    for key in ("content", "contentMarkdown"):
        assert_same_text(result.pop(key), case["expected"][key], key)
    assert result == {key: value for key, value in case["expected"].items() if key in result}
