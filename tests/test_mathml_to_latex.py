import json
from collections import defaultdict
from pathlib import Path

import pytest

from pydefuddle.mathml_to_latex import MathMLConversionError, convert

CASES = defaultdict(list)
for case in json.loads((Path(__file__).parent / "parity" / "mathml_cases.json").read_text(encoding="utf-8")):
    CASES[case["group"]].append(case)


def _convert_or_none(mathml):
    try:
        return convert(mathml)
    except MathMLConversionError:
        return None


@pytest.mark.parametrize("group", CASES)
def test_matches_upstream(group):
    mismatches = [
        (case["input"][:500], case["output"], actual)
        for case in CASES[group]
        if (actual := _convert_or_none(case["input"])) != case["output"]
    ]
    assert mismatches == []


def test_raises_on_wrong_child_count():
    with pytest.raises(MathMLConversionError, match="mfrac tag must have exactly 2 children"):
        convert("<math><mfrac><mi>x</mi></mfrac></math>")
