"""Port of upstream temml's ``contrib/mhchem/mhchem.js``, the ``\\ce`` and ``\\pu`` macros.

The dist bundle defines both macros, so ``renderToString`` reaches this code.
"""

from __future__ import annotations

from functools import cache
from typing import Any, NamedTuple

from pydefuddle._js import JsRegExp, js_re
from pydefuddle.temml.define import define_macro
from pydefuddle.temml.utils import js_string, js_truthy

Buffer = dict[str, Any]


class MhchemError(Exception):
    """One of the arrays mhchem throws, which upstream lets escape ``renderToString``."""


class Found(NamedTuple):
    match_: Any
    remainder: str


def _match_text(text: str, pattern: Any) -> str | None:
    if isinstance(pattern, str):
        return pattern if text.startswith(pattern) else None
    m = pattern.match(text)
    return m[0] if m else None


def _find_groups(text: str, start: int, end_chars: Any) -> tuple[int, int] | None:
    braces = 0
    i = start
    while i < len(text):
        a = text[i]
        match = _match_text(text[i:], end_chars)
        if match is not None and braces == 0:
            return i, i + len(match)
        if a == "{":
            braces += 1
        elif a == "}":
            if braces == 0:
                raise MhchemError("Extra close brace or missing open brace")
            braces -= 1
        i += 1
    return None


def find_observe_groups(
    text: str,
    beg_excl: Any,
    beg_incl: Any,
    end_incl: Any,
    end_excl: Any,
    beg2_excl: Any = None,
    beg2_incl: Any = None,
    end2_incl: Any = None,
    end2_excl: Any = None,
    combine: bool = False,
) -> Found | None:
    match = _match_text(text, beg_excl)
    if match is None:
        return None
    text = text[len(match) :]
    match = _match_text(text, beg_incl)
    if match is None:
        return None
    e = _find_groups(text, len(match), end_incl if js_truthy(end_incl) else end_excl)
    if e is None:
        return None
    match1 = text[: (e[1] if js_truthy(end_incl) else e[0])]
    if not (js_truthy(beg2_excl) or js_truthy(beg2_incl)):
        return Found(match1, text[e[1] :])
    group2 = find_observe_groups(text[e[1] :], beg2_excl, beg2_incl, end2_incl, end2_excl)
    if group2 is None:
        return None
    match_ret = [match1, group2.match_]
    return Found("".join(js_string(part) for part in match_ret) if combine else match_ret, group2.remainder)


_SIGNED_EXPONENT = js_re(
    r"/^(\+\-|\+\/\-|\+|\-|\\pm\s?)?([0-9]+(?:[,.][0-9]+)?|[0-9]*(?:\.[0-9]+))?"
    r"(\((?:[0-9]+(?:[,.][0-9]+)?|[0-9]*(?:\.[0-9]+))\))?"
    r"(?:([eE]|\s*(\*|x|\\times|\u00D7)\s*10\^)([+\-]?[0-9]+|\{[+\-]?[0-9]+\}))?/"
)
_SIGNED_POWER = js_re(
    r"/^(\+\-|\+\/\-|\+|\-|\\pm\s?)?([0-9]+(?:[,.][0-9]+)?|[0-9]*(?:\.[0-9]+)?)\^([+\-]?[0-9]+|\{[+\-]?[0-9]+\})/"
)
_AGGREGATION_OPEN = js_re(r"/^\([a-z]{1,3}(?=[\),])/")
_AGGREGATION_END = js_re(r"/^($|[\s,;\)\]\}])/")
_CRYSTAL_SYSTEM = js_re(r"/^(?:\((?:\\ca\s?)?\$[amothc]\$\))/")
_AMOUNT = js_re(
    r"/^(?:(?:(?:\([+\-]?[0-9]+\/[0-9]+\)|[+\-]?(?:[0-9]+|\$[a-z]\$|[a-z])\/[0-9]+|[+\-]?[0-9]+[.,][0-9]+"
    r"|[+\-]?\.[0-9]+|[+\-]?[0-9]+)(?:[a-z](?=\s*[A-Z]))?)|[+\-]?[a-z](?=\s*[A-Z])|\+(?!\s))/"
)
_AMOUNT_TEX = js_re(r"/^\$(?:\(?[+\-]?(?:[0-9]*[a-z]?[+\-])?[0-9]*[a-z](?:[+\-][0-9]*[a-z]?)?\)?|\+|-)\$$/")
_AGGREGATION_ONLY = js_re(r"/^\([a-z]+\)$/")
_FORMULA = js_re(
    r"/^(?:[a-z]|(?:[0-9\ \+\-\,\.\(\)]+[a-z])+[0-9\ \+\-\,\.\(\)]*|(?:[a-z][0-9\ \+\-\,\.\(\)]+)+[a-z]?)$/"
)
_MACRO_WITH_GROUP = js_re(r"/^\\[a-zA-Z]+\{/")
_BEFORE_GROUP = js_re(r"/^(?=\{)/")


def _pattern_signed_exponent(text: str) -> Found | None:
    m = _SIGNED_EXPONENT.match(text)
    if m and m[0]:
        return Found(list(m.groups()), text[len(m[0]) :])
    return None


def _pattern_signed_power(text: str) -> Found | None:
    m = _SIGNED_POWER.match(text)
    if m and m[0]:
        return Found(list(m.groups()), text[len(m[0]) :])
    return None


def _pattern_state_of_aggregation(text: str) -> Found | None:
    a = find_observe_groups(text, "", _AGGREGATION_OPEN, ")", "")  # (aq), (aq,$\infty$), (aq, sat)
    if a and _AGGREGATION_END.match(a.remainder):  # AND end of 'phrase'
        return a
    m = _CRYSTAL_SYSTEM.match(text)  # OR crystal system ($o$) (\ca$c$)
    if m:
        return Found(m[0], text[len(m[0]) :])
    return None


def _pattern_amount(text: str) -> Found | None:
    # e.g. 2, 0.5, 1/2, -2, n/2, +;  $a$ could be added later in parsing
    match = _AMOUNT.match(text)
    if match:
        return Found(match[0], text[len(match[0]) :])
    a = find_observe_groups(text, "", "$", "$", "")
    if a:  # e.g. $2n-1$, $-$
        match = _AMOUNT_TEX.match(a.match_)
        if match:
            return Found(match[0], text[len(match[0]) :])
    return None


def _pattern_formula(text: str) -> Found | None:
    if _AGGREGATION_ONLY.match(text):
        return None  # state of aggregation = no formula
    match = _FORMULA.match(text)
    if match:
        return Found(match[0], text[len(match[0]) :])
    return None


def _groups(*args: Any) -> Any:
    return lambda text: find_observe_groups(text, *args)


@cache
def _patterns() -> dict[str, Any]:
    # Property names must not look like integers ("2") for correct property traversal order, later on.
    return {
        "empty": js_re(r"/^$/"),
        "else": js_re(r"/^./"),
        "else2": js_re(r"/^./"),
        "space": js_re(r"/^\s/"),
        "space A": js_re(r"/^\s(?=[A-Z\\$])/"),
        "space$": js_re(r"/^\s$/"),
        "a-z": js_re(r"/^[a-z]/"),
        "x": js_re(r"/^x/"),
        "x$": js_re(r"/^x$/"),
        "i$": js_re(r"/^i$/"),
        "letters": js_re(
            r"/^(?:[a-zA-Z\u03B1-\u03C9\u0391-\u03A9?@]|(?:\\(?:alpha|beta|gamma|delta|epsilon|zeta|eta|theta"
            r"|iota|kappa|lambda|mu|nu|xi|omicron|pi|rho|sigma|tau|upsilon|phi|chi|psi|omega|Gamma|Delta|Theta"
            r"|Lambda|Xi|Pi|Sigma|Upsilon|Phi|Psi|Omega)(?:\s+|\{\}|(?![a-zA-Z]))))+/"
        ),
        "\\greek": js_re(
            r"/^\\(?:alpha|beta|gamma|delta|epsilon|zeta|eta|theta|iota|kappa|lambda|mu|nu|xi|omicron|pi|rho"
            r"|sigma|tau|upsilon|phi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon|Phi|Psi|Omega)"
            r"(?:\s+|\{\}|(?![a-zA-Z]))/"
        ),
        "one lowercase latin letter $": js_re(r"/^(?:([a-z])(?:$|[^a-zA-Z]))$/"),
        "$one lowercase latin letter$ $": js_re(r"/^\$(?:([a-z])(?:$|[^a-zA-Z]))\$$/"),
        "one lowercase greek letter $": js_re(
            r"/^(?:\$?[\u03B1-\u03C9]\$?|\$?\\(?:alpha|beta|gamma|delta|epsilon|zeta|eta|theta|iota|kappa"
            r"|lambda|mu|nu|xi|omicron|pi|rho|sigma|tau|upsilon|phi|chi|psi|omega)\s*\$?)"
            r"(?:\s+|\{\}|(?![a-zA-Z]))$/"
        ),
        "digits": js_re(r"/^[0-9]+/"),
        "-9.,9": js_re(r"/^[+\-]?(?:[0-9]+(?:[,.][0-9]+)?|[0-9]*(?:\.[0-9]+))/"),
        "-9.,9 no missing 0": js_re(r"/^[+\-]?[0-9]+(?:[.,][0-9]+)?/"),
        "(-)(9.,9)(e)(99)": _pattern_signed_exponent,
        "(-)(9)^(-9)": _pattern_signed_power,
        "state of aggregation $": _pattern_state_of_aggregation,  # ... or crystal system
        "_{(state of aggregation)}$": js_re(r"/^_\{(\([a-z]{1,3}\))\}/"),
        "{[(": js_re(r"/^(?:\\\{|\[|\()/"),
        ")]}": js_re(r"/^(?:\)|\]|\\\})/"),
        ", ": js_re(r"/^[,;]\s*/"),
        ",": js_re(r"/^[,;]/"),
        ".": js_re(r"/^[.]/"),
        ". ": js_re(r"/^([.\u22C5\u00B7\u2022])\s*/"),
        "...": js_re(r"/^\.\.\.(?=$|[^.])/"),
        "* ": js_re(r"/^([*])\s*/"),
        "^{(...)}": _groups("^{", "", "", "}"),
        "^($...$)": _groups("^", "$", "$", ""),
        "^a": js_re(r"/^\^([0-9]+|[^\\_])/"),
        "^\\x{}{}": _groups("^", _MACRO_WITH_GROUP, "}", "", "", "{", "}", "", True),
        "^\\x{}": _groups("^", _MACRO_WITH_GROUP, "}", ""),
        "^\\x": js_re(r"/^\^(\\[a-zA-Z]+)\s*/"),
        "^(-1)": js_re(r"/^\^(-?\d+)/"),
        "'": js_re(r"/^'/"),
        "_{(...)}": _groups("_{", "", "", "}"),
        "_($...$)": _groups("_", "$", "$", ""),
        "_9": js_re(r"/^_([+\-]?[0-9]+|[^\\])/"),
        "_\\x{}{}": _groups("_", _MACRO_WITH_GROUP, "}", "", "", "{", "}", "", True),
        "_\\x{}": _groups("_", _MACRO_WITH_GROUP, "}", ""),
        "_\\x": js_re(r"/^_(\\[a-zA-Z]+)\s*/"),
        "^_": js_re(r"/^(?:\^(?=_)|\_(?=\^)|[\^_]$)/"),
        "{}": js_re(r"/^\{\}/"),
        "{...}": _groups("", "{", "}", ""),
        "{(...)}": _groups("{", "", "", "}"),
        "$...$": _groups("", "$", "$", ""),
        "${(...)}$": _groups("${", "", "", "}$"),
        "$(...)$": _groups("$", "", "", "$"),
        "=<>": js_re(r"/^[=<>]/"),
        "#": js_re(r"/^[#\u2261]/"),
        "+": js_re(r"/^\+/"),
        # -space -, -; -] -/ -$ -state-of-aggregation
        "-$": js_re(r"/^-(?=[\s_},;\]\/]|$|\([a-z]+\))/"),
        "-9": js_re(r"/^-(?=[0-9])/"),
        "- orbital overlap": js_re(r"/^-(?=(?:[spd]|sp)(?:$|[\s,;\)\]\}]))/"),
        "-": js_re(r"/^-/"),
        "pm-operator": js_re(r"/^(?:\\pm|\$\\pm\$|\+-|\+\/-)/"),
        "operator": js_re(r"/^(?:\+|(?:[\-=<>]|<<|>>|\\approx|\$\\approx\$)(?=\s|$|-?[0-9]))/"),
        "arrowUpDown": js_re(r"/^(?:v|\(v\)|\^|\(\^\))(?=$|[\s,;\)\]\}])/"),
        "\\bond{(...)}": _groups("\\bond{", "", "", "}"),
        "->": js_re(r"/^(?:<->|<-->|->|<-|<=>>|<<=>|<=>|[\u2192\u27F6\u21CC])/"),
        "CMT": js_re(r"/^[CMT](?=\[)/"),
        "[(...)]": _groups("[", "", "", "]"),
        "1st-level escape": js_re(r"/^(&|\\\\|\\hline)\s*/"),
        "\\,": js_re(r"/^(?:\\[,\ ;:])/"),  # \\x - but output no space before
        "\\x{}{}": _groups("", _MACRO_WITH_GROUP, "}", "", "", "{", "}", "", True),
        "\\x{}": _groups("", _MACRO_WITH_GROUP, "}", ""),
        "\\ca": js_re(r"/^\\ca(?:\s+|(?![a-zA-Z]))/"),
        "\\x": js_re(r"/^(?:\\[a-zA-Z]+\s*|\\[_&{}%])/"),
        # Only those with numbers in front, because the others will be formatted correctly anyway.
        "orbital": js_re(r"/^(?:[0-9]{1,2}[spdfgh]|[0-9]{0,2}sp)(?=$|[^a-zA-Z])/"),
        "others": js_re(r"/^[\/~|]/"),
        "\\frac{(...)}": _groups("\\frac{", "", "", "}", "{", "", "", "}"),
        "\\overset{(...)}": _groups("\\overset{", "", "", "}", "{", "", "", "}"),
        "\\underset{(...)}": _groups("\\underset{", "", "", "}", "{", "", "", "}"),
        "\\underbrace{(...)}": _groups("\\underbrace{", "", "", "}_", "{", "", "", "}"),
        "\\color{(...)}0": _groups("\\color{", "", "", "}"),
        "\\color{(...)}{(...)}1": _groups("\\color{", "", "", "}", "{", "", "", "}"),
        "\\color(...){(...)}2": _groups("\\color", "\\", "", _BEFORE_GROUP, "{", "", "", "}"),
        "\\ce{(...)}": _groups("\\ce{", "", "", "}"),
        "oxidation$": js_re(r"/^(?:[+-][IVX]+|\\pm\s*0|\$\\pm\$\s*0)$/"),
        "d-oxidation$": js_re(r"/^(?:[+-]?\s?[IVX]+|\\pm\s*0|\$\\pm\$\s*0)$/"),  # 0 could be oxidation or charge
        "roman numeral": js_re(r"/^[IVX]+/"),
        "1/2$": js_re(r"/^[+\-]?(?:[0-9]+|\$[a-z]\$|[a-z])\/[0-9]+(?:\$[a-z]\$|[a-z])?$/"),
        "amount": _pattern_amount,
        "amount2": _pattern_amount,
        "(KV letters),": js_re(r"/^(?:[A-Z][a-z]{0,2}|i)(?=,)/"),
        "formula$": _pattern_formula,
        "uprightEntities": js_re(r"/^(?:pH|pOH|pC|pK|iPr|iBu)(?=$|[^a-zA-Z])/"),
        "/": js_re(r"/^\s*(\/)\s*/"),
        "//": js_re(r"/^\s*(\/\/)\s*/"),
        "*": js_re(r"/^\s*[*.]\s*/"),
    }


def match_pattern(name: str, text: str) -> Found | None:
    """``patterns.match_``: look for the pattern called ``name`` at the start of ``text``."""
    pattern = _patterns().get(name)
    if pattern is None:
        raise MhchemError(f"mhchem bug P. Please report. ({name})")  # Trying to use non-existing pattern
    if not isinstance(pattern, JsRegExp):
        return pattern(text)
    match = pattern.match(text)
    if match:
        groups = match.groups()
        if len(groups) > 1 and groups[1]:
            mm: Any = [match[1], match[2]]
        elif groups and groups[0]:
            mm = match[1]
        else:
            mm = match[0]
        return Found(mm, text[len(match[0]) :])
    return None


def _at(value: Any, index: int) -> Any:
    """``value[index]``, which is ``undefined`` past the end upstream."""
    return value[index] if index < len(value) else None


def concat_array(a: list, b: Any) -> None:
    if js_truthy(b):
        if isinstance(b, list):
            a.extend(b)
        else:
            a.append(b)


#
# Generic state machine actions
#


def _append(key: str) -> Any:
    def action(buffer: Buffer, m: Any, option: Any) -> None:
        buffer[key] = (buffer.get(key) or "") + m

    return action


_HALF = js_re(r"/^([0-9]+|\$[a-z]\$|[a-z])\/([0-9]+)(\$[a-z]\$|[a-z])?$/")
_DIGITS_ONLY = js_re(r"/^[0-9]+$/")
_TRAILING_SPACE = js_re(r"/\s*$/")
_DECIMAL_MARK = js_re(r"/[,.]/")


def _action_half(buffer: Buffer, m: Any, option: Any) -> list:
    ret: list = []
    if _LEADING_SIGN.match(m):
        ret.append(m[0:1])
        m = m[1:]
    n = list(_HALF.match(m).groups())
    n[0] = n[0].replace("$", "")
    ret.append({"type_": "frac", "p1": n[0], "p2": n[1]})
    if n[2]:
        n[2] = n[2].replace("$", "")
        ret.append({"type_": "tex-math", "p1": n[2]})
    return ret


def _text_group(buffer: Buffer, m: Any, option: Any) -> list:
    ret: list = ["{"]
    concat_array(ret, go(m, "text"))
    ret.append("}")
    return ret


GENERIC_ACTIONS: dict[str, Any] = {
    "a=": _append("a"),
    "b=": _append("b"),
    "p=": _append("p"),
    "o=": _append("o"),
    "q=": _append("q"),
    "d=": _append("d"),
    "rm=": _append("rm"),
    "text=": _append("text_"),
    "insert": lambda buffer, m, a: {"type_": a},
    "insert+p1": lambda buffer, m, a: {"type_": a, "p1": m},
    "insert+p1+p2": lambda buffer, m, a: {"type_": a, "p1": m[0], "p2": m[1]},
    "copy": lambda buffer, m, a: m,
    "rm": lambda buffer, m, a: {"type_": "rm", "p1": m or ""},
    "text": lambda buffer, m, a: go(m, "text"),
    "{text}": _text_group,
    "tex-math": lambda buffer, m, a: go(m, "tex-math"),
    "tex-math tight": lambda buffer, m, a: go(m, "tex-math tight"),
    "bond": lambda buffer, m, k: {"type_": "bond", "kind_": k or m},
    "color0-output": lambda buffer, m, a: {"type_": "color0", "color": _at(m, 0)},
    "ce": lambda buffer, m, a: go(m),
    "1/2": _action_half,
    "9,9": lambda buffer, m, a: go(m, "9,9"),
}


def create_transitions(o: dict[str, dict[str, dict]]) -> dict[str, list]:
    """Convert ``{ letter: { state: { action_: output } } }`` to ``{ state: [{pattern, task}] }``."""
    transitions: dict[str, list] = {}
    # 1. Collect all states.
    for pattern in o:
        for state in o[pattern]:
            state_array = state.split("|")
            o[pattern][state]["stateArray"] = state_array
            for name in state_array:
                transitions[name] = []
    # 2. Fill states.
    for pattern in o:
        for state in o[pattern]:
            state_array = o[pattern][state].get("stateArray") or []
            for name in state_array:
                # 2a. Normalize actions into an array: 'text=' ==> [{type_: 'text='}]
                p = o[pattern][state]
                if js_truthy(p.get("action_")):
                    actions = p["action_"] if isinstance(p["action_"], list) else [p["action_"]]
                    p["action_"] = [{"type_": a} if isinstance(a, str) else a for a in actions]
                else:
                    p["action_"] = []
                # 2b. Multi-insert.
                for single in pattern.split("|"):
                    if name == "*":  # insert into all
                        for t in transitions:
                            transitions[t].append({"pattern": single, "task": p})
                    else:
                        transitions[name].append({"pattern": single, "task": p})
    return transitions


#
# \ce state machine actions
#


def _ce_o_after_d(machine: dict, buffer: Buffer, m: Any, option: Any) -> Any:
    if _DIGITS_ONLY.match(buffer.get("d") or ""):
        tmp = buffer.get("d")
        buffer["d"] = None
        ret = machine["actions"]["output"](buffer, None, None)
        buffer["b"] = tmp
    else:
        ret = machine["actions"]["output"](buffer, None, None)
    GENERIC_ACTIONS["o="](buffer, m, None)
    return ret


def _ce_d_kv(buffer: Buffer, m: Any, option: Any) -> None:
    buffer["d"] = m
    buffer["dType"] = "kv"


def _ce_charge_or_bond(machine: dict, buffer: Buffer, m: Any, option: Any) -> Any:
    if buffer.get("beginsWithBond"):
        ret: list = []
        concat_array(ret, machine["actions"]["output"](buffer, None, None))
        concat_array(ret, GENERIC_ACTIONS["bond"](buffer, m, "-"))
        return ret
    buffer["d"] = m
    return None


def _ce_minus_after_o_d(machine: dict, buffer: Buffer, m: Any, is_after_d: Any) -> Any:
    c1 = match_pattern("orbital", buffer.get("o") or "")
    c2 = match_pattern("one lowercase greek letter $", buffer.get("o") or "")
    c3 = match_pattern("one lowercase latin letter $", buffer.get("o") or "")
    c4 = match_pattern("$one lowercase latin letter$ $", buffer.get("o") or "")
    hyphen_follows = m == "-" and bool((c1 and c1.remainder == "") or c2 or c3 or c4)
    if (
        hyphen_follows
        and not buffer.get("a")
        and not buffer.get("b")
        and not buffer.get("p")
        and not buffer.get("d")
        and not buffer.get("q")
        and not c1
        and c3
    ):
        buffer["o"] = "$" + buffer["o"] + "$"
    ret: list = []
    if hyphen_follows:
        concat_array(ret, machine["actions"]["output"](buffer, None, None))
        ret.append({"type_": "hyphen"})
    else:
        c1 = match_pattern("digits", buffer.get("d") or "")
        if is_after_d and c1 and c1.remainder == "":
            concat_array(ret, GENERIC_ACTIONS["d="](buffer, m, None))
            concat_array(ret, machine["actions"]["output"](buffer, None, None))
        else:
            concat_array(ret, machine["actions"]["output"](buffer, None, None))
            concat_array(ret, GENERIC_ACTIONS["bond"](buffer, m, "-"))
    return ret


def _ce_a_to_o(buffer: Buffer, m: Any, option: Any) -> None:
    buffer["o"] = buffer.get("a")
    buffer["a"] = None


def _ce_comma(buffer: Buffer, m: Any, option: Any) -> dict:
    a = _TRAILING_SPACE.replace(m, "")
    with_space = a != m
    if with_space and buffer["parenthesisLevel"] == 0:
        return {"type_": "comma enumeration L", "p1": a}
    return {"type_": "comma enumeration M", "p1": a}


def _ce_output(buffer: Buffer, m: Any, entity_follows: Any) -> Any:
    # entityFollows:
    #   undefined = if we have nothing else to output, also ignore the just read space (buffer.sb)
    #   1 = an entity follows, never omit the space if there was one just read before (states 1)
    #   2 = 1 + the entity can have an amount, so output a\, instead of converting it to o (states a|as)
    ret: Any
    if not buffer.get("r"):
        ret = []
        if not any(buffer.get(key) for key in ("a", "b", "p", "o", "q", "d")) and not entity_follows:
            pass
        else:
            if buffer.get("sb"):
                ret.append({"type_": "entitySkip"})
            if (
                not buffer.get("o")
                and not buffer.get("q")
                and not buffer.get("d")
                and not buffer.get("b")
                and not buffer.get("p")
                and entity_follows != 2
            ):
                buffer["o"] = buffer.get("a")
                buffer["a"] = None
            elif (
                not buffer.get("o")
                and not buffer.get("q")
                and not buffer.get("d")
                and (buffer.get("b") or buffer.get("p"))
            ):
                buffer["o"] = buffer.get("a")
                buffer["d"] = buffer.get("b")
                buffer["q"] = buffer.get("p")
                buffer["a"] = buffer["b"] = buffer["p"] = None
            else:
                if (
                    buffer.get("o")
                    and buffer.get("dType") == "kv"
                    and match_pattern("d-oxidation$", buffer.get("d") or "")
                ):
                    buffer["dType"] = "oxidation"
                elif buffer.get("o") and buffer.get("dType") == "kv" and not buffer.get("q"):
                    buffer["dType"] = None
            ret.append(
                {
                    "type_": "chemfive",
                    "a": go(buffer.get("a"), "a"),
                    "b": go(buffer.get("b"), "bd"),
                    "p": go(buffer.get("p"), "pq"),
                    "o": go(buffer.get("o"), "o"),
                    "q": go(buffer.get("q"), "pq"),
                    "d": go(buffer.get("d"), "oxidation" if buffer.get("dType") == "oxidation" else "bd"),
                    "dType": buffer.get("dType"),
                }
            )
    else:  # r
        if buffer.get("rdt") == "M":
            rd = go(buffer.get("rd"), "tex-math")
        elif buffer.get("rdt") == "T":
            rd = [{"type_": "text", "p1": buffer.get("rd") or ""}]
        else:
            rd = go(buffer.get("rd"))
        if buffer.get("rqt") == "M":
            rq = go(buffer.get("rq"), "tex-math")
        elif buffer.get("rqt") == "T":
            rq = [{"type_": "text", "p1": buffer.get("rq") or ""}]
        else:
            rq = go(buffer.get("rq"))
        ret = {"type_": "arrow", "r": buffer.get("r"), "rd": rd, "rq": rq}
    for key in list(buffer):
        if key not in ("parenthesisLevel", "beginsWithBond"):
            del buffer[key]
    return ret


def _ce_oxidation_output(buffer: Buffer, m: Any, option: Any) -> list:
    ret: list = ["{"]
    concat_array(ret, go(m, "oxidation"))
    ret.append("}")
    return ret


def _two_group(type_: str) -> Any:
    return lambda buffer, m, option: {"type_": type_, "p1": go(m[0]), "p2": go(m[1])}


def _ce_actions() -> dict[str, Any]:
    machine: dict = {}
    actions = {
        "o after d": lambda buffer, m, option: _ce_o_after_d(machine, buffer, m, option),
        "d= kv": _ce_d_kv,
        "charge or bond": lambda buffer, m, option: _ce_charge_or_bond(machine, buffer, m, option),
        "- after o/d": lambda buffer, m, option: _ce_minus_after_o_d(machine, buffer, m, option),
        "a to o": _ce_a_to_o,
        "sb=true": lambda buffer, m, option: buffer.__setitem__("sb", True),
        "sb=false": lambda buffer, m, option: buffer.__setitem__("sb", False),
        "beginsWithBond=true": lambda buffer, m, option: buffer.__setitem__("beginsWithBond", True),
        "beginsWithBond=false": lambda buffer, m, option: buffer.__setitem__("beginsWithBond", False),
        "parenthesisLevel++": lambda buffer, m, option: buffer.__setitem__(
            "parenthesisLevel", buffer["parenthesisLevel"] + 1
        ),
        "parenthesisLevel--": lambda buffer, m, option: buffer.__setitem__(
            "parenthesisLevel", buffer["parenthesisLevel"] - 1
        ),
        "state of aggregation": lambda buffer, m, option: {
            "type_": "state of aggregation",
            "p1": go(m, "o"),
        },
        "comma": _ce_comma,
        "output": _ce_output,
        "oxidation-output": _ce_oxidation_output,
        "frac-output": lambda buffer, m, option: {"type_": "frac-ce", "p1": go(m[0]), "p2": go(m[1])},
        "overset-output": _two_group("overset"),
        "underset-output": _two_group("underset"),
        "underbrace-output": _two_group("underbrace"),
        "color-output": lambda buffer, m, option: {"type_": "color", "color1": m[0], "color2": go(m[1])},
        "r=": _assign("r"),
        "rdt=": _assign("rdt"),
        "rd=": _assign("rd"),
        "rqt=": _assign("rqt"),
        "rq=": _assign("rq"),
        "operator": lambda buffer, m, p1: {"type_": "operator", "kind_": p1 or m},
    }
    machine["actions"] = actions
    return machine


def _assign(key: str) -> Any:
    def action(buffer: Buffer, m: Any, option: Any) -> None:
        buffer[key] = m

    return action


def _text_output(buffer: Buffer, m: Any, option: Any) -> Any:
    if buffer.get("text_"):
        ret = {"type_": "text", "p1": buffer["text_"]}
        buffer.clear()
        return ret
    return None


def _tex_math_output(buffer: Buffer, m: Any, option: Any) -> Any:
    if buffer.get("o"):
        ret = {"type_": "tex-math", "p1": buffer["o"]}
        buffer.clear()
        return ret
    return None


def _pu_enumber(buffer: Buffer, m: Any, option: Any) -> list:
    ret: list = []
    if m[0] == "+-" or m[0] == "+/-":
        ret.append("\\pm ")
    elif m[0]:
        ret.append(m[0])
    if m[1]:
        concat_array(ret, go(m[1], "pu-9,9"))
        if m[2]:
            if _DECIMAL_MARK.match(m[2]):
                concat_array(ret, go(m[2], "pu-9,9"))
            else:
                ret.append(m[2])
        m[3] = m[4] or m[3]
        if m[3]:
            m[3] = m[3].strip()
            if m[3] == "e" or m[3][0:1] == "*":
                ret.append({"type_": "cdot"})
            else:
                ret.append({"type_": "times"})
    if m[3]:
        ret.append("10^{" + js_string(m[5]) + "}")
    return ret


def _pu_number_power(buffer: Buffer, m: Any, option: Any) -> list:
    ret: list = []
    if m[0] == "+-" or m[0] == "+/-":
        ret.append("\\pm ")
    elif m[0]:
        ret.append(m[0])
    concat_array(ret, go(m[1], "pu-9,9"))
    ret.append("^{" + m[2] + "}")
    return ret


_DEGREE_C = js_re(r"/\u00B0C|\^oC|\^\{o\}C/g")
_DEGREE_F = js_re(r"/\u00B0F|\^oF|\^\{o\}F/g")


def _pu_output(buffer: Buffer, m: Any, option: Any) -> Any:
    ret: Any
    md = match_pattern("{(...)}", buffer.get("d") or "")
    if md and md.remainder == "":
        buffer["d"] = md.match_
    mq = match_pattern("{(...)}", buffer.get("q") or "")
    if mq and mq.remainder == "":
        buffer["q"] = mq.match_
    if buffer.get("d"):
        buffer["d"] = _DEGREE_C.replace(buffer["d"], "{}^{\\circ}C")
        buffer["d"] = _DEGREE_F.replace(buffer["d"], "{}^{\\circ}F")
    if buffer.get("q"):  # fraction
        buffer["q"] = _DEGREE_C.replace(buffer["q"], "{}^{\\circ}C")
        buffer["q"] = _DEGREE_F.replace(buffer["q"], "{}^{\\circ}F")
        b5 = {"d": go(buffer.get("d"), "pu"), "q": go(buffer.get("q"), "pu")}
        if buffer.get("o") == "//":
            ret = {"type_": "pu-frac", "p1": b5["d"], "p2": b5["q"]}
        else:
            ret = b5["d"]
            if len(b5["d"]) > 1 or len(b5["q"]) > 1:
                ret.append({"type_": " / "})
            else:
                ret.append({"type_": "/"})
            concat_array(ret, b5["q"])
    else:  # no fraction
        ret = go(buffer.get("d"), "pu-2")
    buffer.clear()
    return ret


def _pu2_output(buffer: Buffer, m: Any, option: Any) -> Any:
    ret: Any = []
    if buffer.get("rm"):
        mrm = match_pattern("{(...)}", buffer.get("rm") or "")
        if mrm and mrm.remainder == "":
            ret = go(mrm.match_, "pu")
        else:
            ret = {"type_": "rm", "p1": buffer["rm"]}
    buffer.clear()
    return ret


def _pu99_output_0(buffer: Buffer, m: Any, option: Any) -> list:
    ret: list = []
    buffer["text_"] = buffer.get("text_") or ""
    if len(buffer["text_"]) > 4:
        a = len(buffer["text_"]) % 3
        if a == 0:
            a = 3
        for i in range(len(buffer["text_"]) - 3, 0, -3):
            ret.append(buffer["text_"][i : i + 3])
            ret.append({"type_": "1000 separator"})
        ret.append(buffer["text_"][0:a])
        ret.reverse()
    else:
        ret.append(buffer["text_"])
    buffer.clear()
    return ret


def _pu99_output_o(buffer: Buffer, m: Any, option: Any) -> list:
    ret: list = []
    buffer["text_"] = buffer.get("text_") or ""
    if len(buffer["text_"]) > 4:
        a = len(buffer["text_"]) - 3
        i = 0
        while i < a:
            ret.append(buffer["text_"][i : i + 3])
            ret.append({"type_": "1000 separator"})
            i += 3
        ret.append(buffer["text_"][i:])
    else:
        ret.append(buffer["text_"])
    buffer.clear()
    return ret


@cache
def _state_machines() -> dict[str, dict]:
    ce = _ce_actions()
    ce["transitions"] = create_transitions(
        {
            "empty": {"*": {"action_": "output"}},
            "else": {"0|1|2": {"action_": "beginsWithBond=false", "revisit": True, "toContinue": True}},
            "oxidation$": {"0": {"action_": "oxidation-output"}},
            "CMT": {"r": {"action_": "rdt=", "nextState": "rt"}, "rd": {"action_": "rqt=", "nextState": "rdt"}},
            "arrowUpDown": {"0|1|2|as": {"action_": ["sb=false", "output", "operator"], "nextState": "1"}},
            "uprightEntities": {"0|1|2": {"action_": ["o=", "output"], "nextState": "1"}},
            "orbital": {"0|1|2|3": {"action_": "o=", "nextState": "o"}},
            "->": {
                "0|1|2|3": {"action_": "r=", "nextState": "r"},
                "a|as": {"action_": ["output", "r="], "nextState": "r"},
                "*": {"action_": ["output", "r="], "nextState": "r"},
            },
            "+": {
                "o": {"action_": "d= kv", "nextState": "d"},
                "d|D": {"action_": "d=", "nextState": "d"},
                "q": {"action_": "d=", "nextState": "qd"},
                "qd|qD": {"action_": "d=", "nextState": "qd"},
                "dq": {"action_": ["output", "d="], "nextState": "d"},
                "3": {"action_": ["sb=false", "output", "operator"], "nextState": "0"},
            },
            "amount": {"0|2": {"action_": "a=", "nextState": "a"}},
            "pm-operator": {
                "0|1|2|a|as": {
                    "action_": ["sb=false", "output", {"type_": "operator", "option": "\\pm"}],
                    "nextState": "0",
                }
            },
            "operator": {"0|1|2|a|as": {"action_": ["sb=false", "output", "operator"], "nextState": "0"}},
            "-$": {
                "o|q": {"action_": ["charge or bond", "output"], "nextState": "qd"},
                "d": {"action_": "d=", "nextState": "d"},
                "D": {"action_": ["output", {"type_": "bond", "option": "-"}], "nextState": "3"},
                "q": {"action_": "d=", "nextState": "qd"},
                "qd": {"action_": "d=", "nextState": "qd"},
                "qD|dq": {"action_": ["output", {"type_": "bond", "option": "-"}], "nextState": "3"},
            },
            "-9": {"3|o": {"action_": ["output", {"type_": "insert", "option": "hyphen"}], "nextState": "3"}},
            "- orbital overlap": {
                "o": {"action_": ["output", {"type_": "insert", "option": "hyphen"}], "nextState": "2"},
                "d": {"action_": ["output", {"type_": "insert", "option": "hyphen"}], "nextState": "2"},
            },
            "-": {
                "0|1|2": {
                    "action_": [
                        {"type_": "output", "option": 1},
                        "beginsWithBond=true",
                        {"type_": "bond", "option": "-"},
                    ],
                    "nextState": "3",
                },
                "3": {"action_": {"type_": "bond", "option": "-"}},
                "a": {"action_": ["output", {"type_": "insert", "option": "hyphen"}], "nextState": "2"},
                "as": {
                    "action_": [{"type_": "output", "option": 2}, {"type_": "bond", "option": "-"}],
                    "nextState": "3",
                },
                "b": {"action_": "b="},
                "o": {"action_": {"type_": "- after o/d", "option": False}, "nextState": "2"},
                "q": {"action_": {"type_": "- after o/d", "option": False}, "nextState": "2"},
                "d|qd|dq": {"action_": {"type_": "- after o/d", "option": True}, "nextState": "2"},
                "D|qD|p": {"action_": ["output", {"type_": "bond", "option": "-"}], "nextState": "3"},
            },
            "amount2": {"1|3": {"action_": "a=", "nextState": "a"}},
            "letters": {
                "0|1|2|3|a|as|b|p|bp|o": {"action_": "o=", "nextState": "o"},
                "q|dq": {"action_": ["output", "o="], "nextState": "o"},
                "d|D|qd|qD": {"action_": "o after d", "nextState": "o"},
            },
            "digits": {
                "o": {"action_": "q=", "nextState": "q"},
                "d|D": {"action_": "q=", "nextState": "dq"},
                "q": {"action_": ["output", "o="], "nextState": "o"},
                "a": {"action_": "o=", "nextState": "o"},
            },
            "space A": {"b|p|bp": {}},
            "space": {
                "a": {"nextState": "as"},
                "0": {"action_": "sb=false"},
                "1|2": {"action_": "sb=true"},
                "r|rt|rd|rdt|rdq": {"action_": "output", "nextState": "0"},
                "*": {"action_": ["output", "sb=true"], "nextState": "1"},
            },
            "1st-level escape": {
                "1|2": {"action_": ["output", {"type_": "insert+p1", "option": "1st-level escape"}]},
                "*": {
                    "action_": ["output", {"type_": "insert+p1", "option": "1st-level escape"}],
                    "nextState": "0",
                },
            },
            "[(...)]": {
                "r|rt": {"action_": "rd=", "nextState": "rd"},
                "rd|rdt": {"action_": "rq=", "nextState": "rdq"},
            },
            "...": {
                "o|d|D|dq|qd|qD": {
                    "action_": ["output", {"type_": "bond", "option": "..."}],
                    "nextState": "3",
                },
                "*": {
                    "action_": [{"type_": "output", "option": 1}, {"type_": "insert", "option": "ellipsis"}],
                    "nextState": "1",
                },
            },
            ". |* ": {
                "*": {
                    "action_": ["output", {"type_": "insert", "option": "addition compound"}],
                    "nextState": "1",
                }
            },
            "state of aggregation $": {"*": {"action_": ["output", "state of aggregation"], "nextState": "1"}},
            "{[(": {
                "a|as|o": {"action_": ["o=", "output", "parenthesisLevel++"], "nextState": "2"},
                "0|1|2|3": {"action_": ["o=", "output", "parenthesisLevel++"], "nextState": "2"},
                "*": {"action_": ["output", "o=", "output", "parenthesisLevel++"], "nextState": "2"},
            },
            ")]}": {
                "0|1|2|3|b|p|bp|o": {"action_": ["o=", "parenthesisLevel--"], "nextState": "o"},
                "a|as|d|D|q|qd|qD|dq": {
                    "action_": ["output", "o=", "parenthesisLevel--"],
                    "nextState": "o",
                },
            },
            ", ": {"*": {"action_": ["output", "comma"], "nextState": "0"}},
            "^_": {"*": {}},  # ^ and _ without a sensible argument
            "^{(...)}|^($...$)": {
                "0|1|2|as": {"action_": "b=", "nextState": "b"},
                "p": {"action_": "b=", "nextState": "bp"},
                "3|o": {"action_": "d= kv", "nextState": "D"},
                "q": {"action_": "d=", "nextState": "qD"},
                "d|D|qd|qD|dq": {"action_": ["output", "d="], "nextState": "D"},
            },
            "^a|^\\x{}{}|^\\x{}|^\\x|'": {
                "0|1|2|as": {"action_": "b=", "nextState": "b"},
                "p": {"action_": "b=", "nextState": "bp"},
                "3|o": {"action_": "d= kv", "nextState": "d"},
                "q": {"action_": "d=", "nextState": "qd"},
                "d|qd|D|qD": {"action_": "d="},
                "dq": {"action_": ["output", "d="], "nextState": "d"},
            },
            "_{(state of aggregation)}$": {"d|D|q|qd|qD|dq": {"action_": ["output", "q="], "nextState": "q"}},
            "_{(...)}|_($...$)|_9|_\\x{}{}|_\\x{}|_\\x": {
                "0|1|2|as": {"action_": "p=", "nextState": "p"},
                "b": {"action_": "p=", "nextState": "bp"},
                "3|o": {"action_": "q=", "nextState": "q"},
                "d|D": {"action_": "q=", "nextState": "dq"},
                "q|qd|qD|dq": {"action_": ["output", "q="], "nextState": "q"},
            },
            "=<>": {
                "0|1|2|3|a|as|o|q|d|D|qd|qD|dq": {
                    "action_": [{"type_": "output", "option": 2}, "bond"],
                    "nextState": "3",
                }
            },
            "#": {
                "0|1|2|3|a|as|o": {
                    "action_": [{"type_": "output", "option": 2}, {"type_": "bond", "option": "#"}],
                    "nextState": "3",
                }
            },
            "{}": {"*": {"action_": {"type_": "output", "option": 1}, "nextState": "1"}},
            "{...}": {
                "0|1|2|3|a|as|b|p|bp": {"action_": "o=", "nextState": "o"},
                "o|d|D|q|qd|qD|dq": {"action_": ["output", "o="], "nextState": "o"},
            },
            "$...$": {
                "a": {"action_": "a="},  # 2$n$
                "0|1|2|3|as|b|p|bp|o": {"action_": "o=", "nextState": "o"},  # not 'amount'
                "as|o": {"action_": "o="},
                "q|d|D|qd|qD|dq": {"action_": ["output", "o="], "nextState": "o"},
            },
            "\\bond{(...)}": {"*": {"action_": [{"type_": "output", "option": 2}, "bond"], "nextState": "3"}},
            "\\frac{(...)}": {"*": {"action_": [{"type_": "output", "option": 1}, "frac-output"], "nextState": "3"}},
            "\\overset{(...)}": {
                "*": {"action_": [{"type_": "output", "option": 2}, "overset-output"], "nextState": "3"}
            },
            "\\underset{(...)}": {
                "*": {"action_": [{"type_": "output", "option": 2}, "underset-output"], "nextState": "3"}
            },
            "\\underbrace{(...)}": {
                "*": {"action_": [{"type_": "output", "option": 2}, "underbrace-output"], "nextState": "3"}
            },
            "\\color{(...)}{(...)}1|\\color(...){(...)}2": {
                "*": {"action_": [{"type_": "output", "option": 2}, "color-output"], "nextState": "3"}
            },
            "\\color{(...)}0": {"*": {"action_": [{"type_": "output", "option": 2}, "color0-output"]}},
            "\\ce{(...)}": {"*": {"action_": [{"type_": "output", "option": 2}, "ce"], "nextState": "3"}},
            "\\,": {"*": {"action_": [{"type_": "output", "option": 1}, "copy"], "nextState": "1"}},
            "\\x{}{}|\\x{}|\\x": {
                "0|1|2|3|a|as|b|p|bp|o|c0": {"action_": ["o=", "output"], "nextState": "3"},
                "*": {"action_": ["output", "o=", "output"], "nextState": "3"},
            },
            "others": {"*": {"action_": [{"type_": "output", "option": 1}, "copy"], "nextState": "3"}},
            "else2": {
                "a": {"action_": "a to o", "nextState": "o", "revisit": True},
                "as": {"action_": ["output", "sb=true"], "nextState": "1", "revisit": True},
                "r|rt|rd|rdt|rdq": {"action_": ["output"], "nextState": "0", "revisit": True},
                "*": {"action_": ["output", "copy"], "nextState": "3"},
            },
        }
    )
    return {
        "ce": ce,
        "a": {
            "transitions": create_transitions(
                {
                    "empty": {"*": {}},
                    "1/2$": {"0": {"action_": "1/2"}},
                    "else": {"0": {"nextState": "1", "revisit": True}},
                    "$(...)$": {"*": {"action_": "tex-math tight", "nextState": "1"}},
                    ",": {"*": {"action_": {"type_": "insert", "option": "commaDecimal"}}},
                    "else2": {"*": {"action_": "copy"}},
                }
            ),
            "actions": {},
        },
        "o": {
            "transitions": create_transitions(
                {
                    "empty": {"*": {}},
                    "1/2$": {"0": {"action_": "1/2"}},
                    "else": {"0": {"nextState": "1", "revisit": True}},
                    "letters": {"*": {"action_": "rm"}},
                    "\\ca": {"*": {"action_": {"type_": "insert", "option": "circa"}}},
                    "\\x{}{}|\\x{}|\\x": {"*": {"action_": "copy"}},
                    "${(...)}$|$(...)$": {"*": {"action_": "tex-math"}},
                    "{(...)}": {"*": {"action_": "{text}"}},
                    "else2": {"*": {"action_": "copy"}},
                }
            ),
            "actions": {},
        },
        "text": {
            "transitions": create_transitions(
                {
                    "empty": {"*": {"action_": "output"}},
                    "{...}": {"*": {"action_": "text="}},
                    "${(...)}$|$(...)$": {"*": {"action_": "tex-math"}},
                    "\\greek": {"*": {"action_": ["output", "rm"]}},
                    "\\,|\\x{}{}|\\x{}|\\x": {"*": {"action_": ["output", "copy"]}},
                    "else": {"*": {"action_": "text="}},
                }
            ),
            "actions": {"output": _text_output},
        },
        "pq": {
            "transitions": create_transitions(
                {
                    "empty": {"*": {}},
                    "state of aggregation $": {"*": {"action_": "state of aggregation"}},
                    "i$": {"0": {"nextState": "!f", "revisit": True}},
                    "(KV letters),": {"0": {"action_": "rm", "nextState": "0"}},
                    "formula$": {"0": {"nextState": "f", "revisit": True}},
                    "1/2$": {"0": {"action_": "1/2"}},
                    "else": {"0": {"nextState": "!f", "revisit": True}},
                    "${(...)}$|$(...)$": {"*": {"action_": "tex-math"}},
                    "{(...)}": {"*": {"action_": "text"}},
                    "a-z": {"f": {"action_": "tex-math"}},
                    "letters": {"*": {"action_": "rm"}},
                    "-9.,9": {"*": {"action_": "9,9"}},
                    ",": {"*": {"action_": {"type_": "insert+p1", "option": "comma enumeration S"}}},
                    "\\color{(...)}{(...)}1|\\color(...){(...)}2": {"*": {"action_": "color-output"}},
                    "\\color{(...)}0": {"*": {"action_": "color0-output"}},
                    "\\ce{(...)}": {"*": {"action_": "ce"}},
                    "\\,|\\x{}{}|\\x{}|\\x": {"*": {"action_": "copy"}},
                    "else2": {"*": {"action_": "copy"}},
                }
            ),
            "actions": {
                "state of aggregation": lambda buffer, m, option: {
                    "type_": "state of aggregation subscript",
                    "p1": go(m, "o"),
                },
                "color-output": lambda buffer, m, option: {
                    "type_": "color",
                    "color1": m[0],
                    "color2": go(m[1], "pq"),
                },
            },
        },
        "bd": {
            "transitions": create_transitions(
                {
                    "empty": {"*": {}},
                    "x$": {"0": {"nextState": "!f", "revisit": True}},
                    "formula$": {"0": {"nextState": "f", "revisit": True}},
                    "else": {"0": {"nextState": "!f", "revisit": True}},
                    "-9.,9 no missing 0": {"*": {"action_": "9,9"}},
                    ".": {"*": {"action_": {"type_": "insert", "option": "electron dot"}}},
                    "a-z": {"f": {"action_": "tex-math"}},
                    "x": {"*": {"action_": {"type_": "insert", "option": "KV x"}}},
                    "letters": {"*": {"action_": "rm"}},
                    "'": {"*": {"action_": {"type_": "insert", "option": "prime"}}},
                    "${(...)}$|$(...)$": {"*": {"action_": "tex-math"}},
                    "{(...)}": {"*": {"action_": "text"}},
                    "\\color{(...)}{(...)}1|\\color(...){(...)}2": {"*": {"action_": "color-output"}},
                    "\\color{(...)}0": {"*": {"action_": "color0-output"}},
                    "\\ce{(...)}": {"*": {"action_": "ce"}},
                    "\\,|\\x{}{}|\\x{}|\\x": {"*": {"action_": "copy"}},
                    "else2": {"*": {"action_": "copy"}},
                }
            ),
            "actions": {
                "color-output": lambda buffer, m, option: {
                    "type_": "color",
                    "color1": m[0],
                    "color2": go(m[1], "bd"),
                }
            },
        },
        "oxidation": {
            "transitions": create_transitions(
                {
                    "empty": {"*": {}},
                    "roman numeral": {"*": {"action_": "roman-numeral"}},
                    "${(...)}$|$(...)$": {"*": {"action_": "tex-math"}},
                    "else": {"*": {"action_": "copy"}},
                }
            ),
            "actions": {"roman-numeral": lambda buffer, m, option: {"type_": "roman numeral", "p1": m or ""}},
        },
        "tex-math": {
            "transitions": create_transitions(
                {
                    "empty": {"*": {"action_": "output"}},
                    "\\ce{(...)}": {"*": {"action_": ["output", "ce"]}},
                    "{...}|\\,|\\x{}{}|\\x{}|\\x": {"*": {"action_": "o="}},
                    "else": {"*": {"action_": "o="}},
                }
            ),
            "actions": {"output": _tex_math_output},
        },
        "tex-math tight": {
            "transitions": create_transitions(
                {
                    "empty": {"*": {"action_": "output"}},
                    "\\ce{(...)}": {"*": {"action_": ["output", "ce"]}},
                    "{...}|\\,|\\x{}{}|\\x{}|\\x": {"*": {"action_": "o="}},
                    "-|+": {"*": {"action_": "tight operator"}},
                    "else": {"*": {"action_": "o="}},
                }
            ),
            "actions": {
                "tight operator": lambda buffer, m, option: buffer.__setitem__(
                    "o", (buffer.get("o") or "") + "{" + m + "}"
                ),
                "output": _tex_math_output,
            },
        },
        "9,9": {
            "transitions": create_transitions(
                {
                    "empty": {"*": {}},
                    ",": {"*": {"action_": "comma"}},
                    "else": {"*": {"action_": "copy"}},
                }
            ),
            "actions": {"comma": lambda buffer, m, option: {"type_": "commaDecimal"}},
        },
        "pu": {
            "transitions": create_transitions(
                {
                    "empty": {"*": {"action_": "output"}},
                    "space$": {"*": {"action_": ["output", "space"]}},
                    "{[(|)]}": {"0|a": {"action_": "copy"}},
                    "(-)(9)^(-9)": {"0": {"action_": "number^", "nextState": "a"}},
                    "(-)(9.,9)(e)(99)": {"0": {"action_": "enumber", "nextState": "a"}},
                    "space": {"0|a": {}},
                    "pm-operator": {"0|a": {"action_": {"type_": "operator", "option": "\\pm"}, "nextState": "0"}},
                    "operator": {"0|a": {"action_": "copy", "nextState": "0"}},
                    "//": {"d": {"action_": "o=", "nextState": "/"}},
                    "/": {"d": {"action_": "o=", "nextState": "/"}},
                    "{...}|else": {
                        "0|d": {"action_": "d=", "nextState": "d"},
                        "a": {"action_": ["space", "d="], "nextState": "d"},
                        "/|q": {"action_": "q=", "nextState": "q"},
                    },
                }
            ),
            "actions": {
                "enumber": _pu_enumber,
                "number^": _pu_number_power,
                "operator": lambda buffer, m, p1: {"type_": "operator", "kind_": p1 or m},
                "space": lambda buffer, m, option: {"type_": "pu-space-1"},
                "output": _pu_output,
            },
        },
        "pu-2": {
            "transitions": create_transitions(
                {
                    "empty": {"*": {"action_": "output"}},
                    "*": {"*": {"action_": ["output", "cdot"], "nextState": "0"}},
                    "\\x": {"*": {"action_": "rm="}},
                    "space": {"*": {"action_": ["output", "space"], "nextState": "0"}},
                    "^{(...)}|^(-1)": {"1": {"action_": "^(-1)"}},
                    "-9.,9": {
                        "0": {"action_": "rm=", "nextState": "0"},
                        "1": {"action_": "^(-1)", "nextState": "0"},
                    },
                    "{...}|else": {"*": {"action_": "rm=", "nextState": "1"}},
                }
            ),
            "actions": {
                "cdot": lambda buffer, m, option: {"type_": "tight cdot"},
                "^(-1)": lambda buffer, m, option: buffer.__setitem__("rm", buffer["rm"] + "^{" + m + "}"),
                "space": lambda buffer, m, option: {"type_": "pu-space-2"},
                "output": _pu2_output,
            },
        },
        "pu-9,9": {
            "transitions": create_transitions(
                {
                    "empty": {"0": {"action_": "output-0"}, "o": {"action_": "output-o"}},
                    ",": {"0": {"action_": ["output-0", "comma"], "nextState": "o"}},
                    ".": {"0": {"action_": ["output-0", "copy"], "nextState": "o"}},
                    "else": {"*": {"action_": "text="}},
                }
            ),
            "actions": {
                "comma": lambda buffer, m, option: {"type_": "commaDecimal"},
                "output-0": _pu99_output_0,
                "output-o": _pu99_output_o,
            },
        },
    }


_NEWLINE = js_re(r"/\n/g")
_UNICODE_MINUS = js_re(r"/[\u2212\u2013\u2014\u2010]/g")
_UNICODE_ELLIPSIS = js_re(r"/[\u2026]/g")


def go(text: Any, state_machine: str | None = None) -> list:
    """``mhchemParser.go``: parse mhchem syntax, looking through the transitions of a machine."""
    if not js_truthy(text):
        return []
    if state_machine is None:
        state_machine = "ce"
    state = "0"
    #
    # String buffers for parsing:
    #
    # buffer.a == amount             buffer.r == arrow
    # buffer.o == element            buffer.rdt == arrow, script above, type
    # buffer.b == left superscript   buffer.rd == arrow, script above, content
    # buffer.p == left subscript     buffer.rqt == arrow, script below, type
    # buffer.q == right subscript    buffer.rq == arrow, script below, content
    # buffer.d == right superscript
    #
    # These letters are also used as state names. Other states:
    # 0 == begin of main part (arrow/operator unlikely), 1 == next entity,
    # 2 == next entity (arrow/operator unlikely), 3 == next atom, c == macro
    #
    buffer: Buffer = {"parenthesisLevel": 0}

    text = _NEWLINE.replace(text, " ")
    text = _UNICODE_MINUS.replace(text, "-")
    text = _UNICODE_ELLIPSIS.replace(text, "...")

    last_input = None
    watchdog = 10
    output: list = []
    while True:
        if last_input != text:
            watchdog = 10
            last_input = text
        else:
            watchdog -= 1
        # Find actions in the transition table.
        machine = _state_machines()[state_machine]
        t = machine["transitions"][state] if state in machine["transitions"] else machine["transitions"]["*"]
        for entry in t:
            matches = match_pattern(entry["pattern"], text)
            if matches:
                # Execute actions.
                task = entry["task"]
                for action in task["action_"]:
                    if action["type_"] in machine["actions"]:
                        o = machine["actions"][action["type_"]](buffer, matches.match_, action.get("option"))
                    elif action["type_"] in GENERIC_ACTIONS:
                        o = GENERIC_ACTIONS[action["type_"]](buffer, matches.match_, action.get("option"))
                    else:  # Trying to use non-existing action
                        raise MhchemError(f"mhchem bug A. Please report. ({action['type_']})")
                    concat_array(output, o)
                # Set the next state, shorten the input, continue with the next character
                # (= apply only one transition per position).
                state = task.get("nextState") or state
                if len(text) > 0:
                    if not task.get("revisit"):
                        text = matches.remainder
                    if not task.get("toContinue"):
                        break
                else:
                    return output
        # Prevent an infinite loop.
        if watchdog <= 0:
            raise MhchemError("mhchem bug U. Please report.")  # Unexpected character


#
# texify: take mhchemParser output and convert it to TeX
#

_ARROWS = {
    "->": "\\yields",
    "\u2192": "\\yields",
    "\u27f6": "\\yields",
    "<-": "\\yieldsLeft",
    "<->": "\\mesomerism",
    "<-->": "\\yieldsLeftRight",
    "<=>": "\\chemequilibrium",
    "\u21cc": "\\chemequilibrium",
    "<=>>": "\\equilibriumRight",
    "<<=>": "\\equilibriumLeft",
}
_BONDS = {
    "-": "{-}",
    "1": "{-}",
    "=": "{=}",
    "2": "{=}",
    "#": "{\\equiv}",
    "3": "{\\equiv}",
    "~": "{\\tripleDash}",
    "~-": "{\\tripleDashOverLine}",
    "~=": "{\\tripleDashOverDoubleLine}",
    "~--": "{\\tripleDashOverDoubleLine}",
    "-~-": "{\\tripleDashBetweenDoubleLine}",
    "...": "{{\\cdot}{\\cdot}{\\cdot}}",
    "....": "{{\\cdot}{\\cdot}{\\cdot}{\\cdot}}",
    "->": "{\\rightarrow}",
    "<-": "{\\leftarrow}",
    "<": "{<}",
    ">": "{>}",
}
_OPERATORS = {
    "+": " {}+{} ",
    "-": " {}-{} ",
    "=": " {}={} ",
    "<": " {}<{} ",
    ">": " {}>{} ",
    "<<": " {}\\ll{} ",
    ">>": " {}\\gg{} ",
    "\\pm": " {}\\pm{} ",
    "\\approx": " {}\\approx{} ",
    "$\\approx$": " {}\\approx{} ",
    "v": " \\downarrow{} ",
    "(v)": " \\downarrow{} ",
    "^": " \\uparrow{} ",
    "(^)": " \\uparrow{} ",
}
_SIMPLE = {
    "space": " ",
    "entitySkip": "~",
    "pu-space-1": "~",
    "pu-space-2": "\\mkern3mu ",
    "1000 separator": "\\mkern2mu ",
    "commaDecimal": "{,}",
    "hyphen": "\\text{-}",
    "addition compound": "\\,{\\cdot}\\,",
    "electron dot": "\\mkern1mu \\text{\\textbullet}\\mkern1mu ",
    "KV x": "{\\times}",
    "prime": "\\prime ",
    "cdot": "\\cdot ",
    "tight cdot": "\\mkern1mu{\\cdot}\\mkern1mu ",
    "times": "\\times ",
    "circa": "{\\sim}",
    "^": "uparrow",
    "v": "downarrow",
    "ellipsis": "\\ldots ",
    "/": "/",
    " / ": "\\,/\\,",
}
_ENUMERATION = {
    "comma enumeration L": "\\mkern6mu ",
    "comma enumeration M": "\\mkern3mu ",
    "comma enumeration S": "\\mkern1mu ",
}
_LEADING_SIGN = js_re(r"/^[+\-]/")
_SCRIPT = js_re(r"/[\^_]/")


def texify(input_: Any, is_inner: bool = False) -> str:
    """``texify.go``: recursive, max 4 levels."""
    if not js_truthy(input_):
        return ""
    res = ""
    cee = False
    for inputi in input_:
        if isinstance(inputi, str):
            res += inputi
        else:
            res += _texify_one(inputi)
            if inputi["type_"] == "1st-level escape":
                cee = True
    if not is_inner and not cee and res:
        res = "{" + res + "}"
    return res


def _texify_inner(input_: Any) -> Any:
    if not js_truthy(input_):
        return input_
    return texify(input_, True)


def _texify_chemfive(buf: dict) -> str:
    res = ""
    b5 = {key: _texify_inner(buf.get(key)) for key in ("a", "b", "p", "o", "q", "d")}
    # a
    if b5["a"]:
        if _LEADING_SIGN.match(b5["a"]):
            b5["a"] = "{" + b5["a"] + "}"
        res += b5["a"] + "\\,"
    # b and p
    if b5["b"] or b5["p"]:
        res += "{\\vphantom{X}}"
        res += "^{\\hphantom{" + (b5["b"] or "") + "}}_{\\hphantom{" + (b5["p"] or "") + "}}"
        res += "{\\vphantom{X}}"
        # Upstream removed \smash[t] until WebKit renders <mpadded> with height="0" properly.
        res += "^{\\vphantom{2}\\mathllap{" + (b5["b"] or "") + "}}"
        res += "_{\\vphantom{2}\\mathllap{" + (b5["p"] or "") + "}}"
    # o
    if b5["o"]:
        if _LEADING_SIGN.match(b5["o"]):
            b5["o"] = "{" + b5["o"] + "}"
        res += b5["o"]
    # q and d
    if buf.get("dType") == "kv":
        if b5["d"] or b5["q"]:
            res += "{\\vphantom{X}}"
        if b5["d"]:
            res += "^{" + b5["d"] + "}"
        if b5["q"]:
            res += "_{" + b5["q"] + "}"
    elif buf.get("dType") == "oxidation":
        if b5["d"]:
            res += "{\\vphantom{X}}"
            res += "^{" + b5["d"] + "}"
        if b5["q"]:
            # A Firefox bug adds a bogus depth to <mphantom>, so upstream uses {} for \vphantom{X}.
            res += "{{}}"
            res += "_{" + b5["q"] + "}"
    else:
        if b5["q"]:
            res += "{{}}"
            res += "_{" + b5["q"] + "}"
        if b5["d"]:
            res += "{{}}"
            res += "^{" + b5["d"] + "}"
    return res


def _texify_one(buf: dict) -> str:
    type_ = buf["type_"]
    if type_ == "chemfive":
        return _texify_chemfive(buf)
    if type_ in ("rm", "roman numeral"):
        return "\\mathrm{" + buf["p1"] + "}"
    if type_ == "text":
        if _SCRIPT.match(buf["p1"]):
            buf["p1"] = buf["p1"].replace(" ", "~", 1).replace("-", "\\text{-}", 1)
            return "\\mathrm{" + buf["p1"] + "}"
        return "\\text{" + buf["p1"] + "}"
    if type_ == "state of aggregation":
        return "\\mskip2mu " + _texify_inner(buf["p1"])
    if type_ == "state of aggregation subscript":
        return "\\mskip1mu " + _texify_inner(buf["p1"])
    if type_ == "bond":
        if buf["kind_"] not in _BONDS:
            raise MhchemError("mhchem bug T. Please report.")
        return _BONDS[buf["kind_"]]
    if type_ == "frac":
        c = "\\frac{" + buf["p1"] + "}{" + buf["p2"] + "}"
        return "\\mathchoice{\\textstyle" + c + "}{" + c + "}{" + c + "}{" + c + "}"
    if type_ == "pu-frac":
        d = "\\frac{" + _texify_inner(buf["p1"]) + "}{" + _texify_inner(buf["p2"]) + "}"
        return "\\mathchoice{\\textstyle" + d + "}{" + d + "}{" + d + "}{" + d + "}"
    if type_ == "tex-math":
        return buf["p1"] + " "
    if type_ == "frac-ce":
        return "\\frac{" + _texify_inner(buf["p1"]) + "}{" + _texify_inner(buf["p2"]) + "}"
    if type_ == "overset":
        return "\\overset{" + _texify_inner(buf["p1"]) + "}{" + _texify_inner(buf["p2"]) + "}"
    if type_ == "underset":
        return "\\underset{" + _texify_inner(buf["p1"]) + "}{" + _texify_inner(buf["p2"]) + "}"
    if type_ == "underbrace":
        return "\\underbrace{" + _texify_inner(buf["p1"]) + "}_{" + _texify_inner(buf["p2"]) + "}"
    if type_ == "color":
        return "{\\color{" + buf["color1"] + "}{" + _texify_inner(buf["color2"]) + "}}"
    if type_ == "color0":
        return "\\color{" + js_string(buf["color"]) + "}"
    if type_ == "arrow":
        rd = _texify_inner(buf["rd"])
        rq = _texify_inner(buf["rq"])
        if buf["r"] not in _ARROWS:
            raise MhchemError("mhchem bug T. Please report.")
        arrow = _ARROWS[buf["r"]]
        if rq:
            arrow += "[{\\rm " + rq + "}]"
        arrow += "{\\rm " + rd + "}" if rd else "{}"
        return arrow
    if type_ == "operator":
        if buf["kind_"] not in _OPERATORS:
            raise MhchemError("mhchem bug T. Please report.")
        return _OPERATORS[buf["kind_"]]
    if type_ == "1st-level escape":
        return buf["p1"] + " "  # &, \\\\, \\hline
    if type_ in _ENUMERATION:
        return "{" + buf["p1"] + "}" + _ENUMERATION[type_]
    if type_ in _SIMPLE:
        return _SIMPLE[type_]
    # Missing texify rule or unknown MhchemParser output
    raise MhchemError("mhchem bug T. Please report.")


def chem_parse(tokens: list, state_machine: str) -> str:
    """The TeX for the argument of ``\\ce`` or ``\\pu``."""
    # Recreate the argument string from temml's array of tokens.
    text = ""
    expected_loc = tokens[-1].loc.start if tokens else 0
    for token in reversed(tokens):
        if token.loc.start > expected_loc:
            text += " "  # consume_args has eaten a space
            expected_loc = token.loc.start
        text += token.text
        expected_loc += len(token.text)
    # Call the mhchem core parser.
    return texify(go(text, state_machine))


define_macro("\\ce", lambda context: chem_parse(context.consume_args(1)[0], "ce"))
define_macro("\\pu", lambda context: chem_parse(context.consume_args(1)[0], "pu"))
