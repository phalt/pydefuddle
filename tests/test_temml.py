"""pydefuddle.temml must render exactly what the npm package temml 0.13.5 renders."""

import json
from collections import defaultdict
from pathlib import Path

import pytest

from pydefuddle.temml import render_to_string
from pydefuddle.temml.define import ENVIRONMENTS, FUNCTIONS
from pydefuddle.temml.macros import builtin_macros

HERE = Path(__file__).parent

CASES = defaultdict(list)
for case in json.loads((HERE / "parity" / "temml_cases.json").read_text(encoding="utf-8")):
    CASES[case["group"]].append(case)

# The tables that parity/dump-temml-tables.mjs read out of the npm package.
TABLES = json.loads((HERE.parent / "pydefuddle" / "data" / "temml_tables.json").read_text(encoding="utf-8"))


def _render_or_none(latex, display):
    try:
        return render_to_string(latex, display)
    except Exception:  # noqa: BLE001  (null records that upstream throws too)
        return None


@pytest.mark.parametrize("group", CASES)
def test_matches_upstream(group):
    mismatches = [
        (case["input"][:200], case["display"], case["output"], actual)
        for case in CASES[group]
        if (actual := _render_or_none(case["input"], case["display"])) != case["output"]
    ]
    assert mismatches == []


def test_renders_inline_and_display():
    assert render_to_string("x") == "<math><mi>x</mi></math>"
    assert render_to_string("x", True) == (
        '<math display="block" class="tml-display" style="display:block math;"><mi>x</mi></math>'
    )


def test_renders_a_parse_error_as_a_span():
    assert render_to_string("\\frac") == (
        '<span class="temml-error" style="color:#b22222;white-space:pre-line;">\\frac\n\n'
        "ParseError:  Unexpected end of input in a macro argument, expected &#x27;}&#x27; "
        "at end of input: \\frac</span>"
    )


def test_registers_the_same_functions_as_upstream():
    expected = TABLES["functions"]
    assert sorted(FUNCTIONS) == sorted(expected)
    differences = [
        (name, key, getattr(FUNCTIONS[name], attribute), value)
        for name, spec in expected.items()
        for key, attribute, value in (
            ("type", "type", spec.get("type")),
            ("numArgs", "num_args", spec.get("numArgs")),
            ("argTypes", "arg_types", spec.get("argTypes")),
            ("allowedInArgument", "allowed_in_argument", bool(spec.get("allowedInArgument"))),
            ("allowedInText", "allowed_in_text", bool(spec.get("allowedInText"))),
            ("allowedInMath", "allowed_in_math", spec.get("allowedInMath") is not False),
            ("numOptionalArgs", "num_optional_args", spec.get("numOptionalArgs") or 0),
            ("infix", "infix", bool(spec.get("infix"))),
            ("primitive", "primitive", bool(spec.get("primitive"))),
        )
        if getattr(FUNCTIONS[name], attribute) != value
    ]
    assert differences == []


def test_registers_the_same_environments_as_upstream():
    expected = TABLES["environments"]
    assert sorted(ENVIRONMENTS) == sorted(expected)
    assert [(name, ENVIRONMENTS[name].type, ENVIRONMENTS[name].num_args) for name in sorted(expected)] == [
        (name, expected[name].get("type"), expected[name].get("numArgs") or 0) for name in sorted(expected)
    ]


def test_registers_the_same_macros_as_upstream():
    assert sorted(builtin_macros()) == sorted(list(TABLES["macros"]) + TABLES["macroFunctions"])
