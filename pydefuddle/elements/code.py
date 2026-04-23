import re

from bs4 import BeautifulSoup, Tag

from pydefuddle.constants import CODE_LANGUAGES

_LANG_CLASS_PATTERN = re.compile(
    r"language[-_](\w+)|lang[-_](\w+)|highlight[-_](\w+)|(?:^|\s)(python|javascript|typescript|"
    r"java|ruby|go|rust|cpp|c\+\+|csharp|php|swift|kotlin|bash|shell|sql|html|css|json|yaml|xml|"
    r"markdown|dockerfile)\b",
    re.I,
)


def _detect_language(tag: Tag) -> str:
    classes = " ".join(tag.get("class", []) if isinstance(tag.get("class"), list) else [tag.get("class", "")])
    data_lang = str(tag.get("data-lang", "") or tag.get("data-language", "") or "")
    if data_lang and data_lang.lower() in CODE_LANGUAGES:
        return data_lang.lower()

    m = _LANG_CLASS_PATTERN.search(classes)
    if m:
        lang = next(g for g in m.groups() if g).lower()
        if lang in CODE_LANGUAGES:
            return lang

    return ""


def _normalize_code(text: str) -> str:
    # Tabs → 4 spaces
    text = text.replace("\t", "    ")
    # Non-breaking spaces → regular
    text = text.replace(" ", " ")
    # Normalize line endings
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Remove trailing whitespace per line
    lines = [line.rstrip() for line in text.split("\n")]
    # Dedent: find minimum indentation of non-empty lines
    non_empty = [line for line in lines if line.strip()]
    if non_empty:
        min_indent = min(len(line) - len(line.lstrip()) for line in non_empty)
        lines = [line[min_indent:] if len(line) >= min_indent else line for line in lines]
    # Strip leading/trailing blank lines
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)


def _remove_ui_elements(code_block: Tag) -> None:
    for btn in code_block.find_all(["button", "span", "div"]):
        if not isinstance(btn, Tag):
            continue
        text = btn.get_text(strip=True)
        # Remove copy buttons and short toolbar labels (≤5 words)
        if len(text.split()) <= 5:
            classes = " ".join(btn.get("class", []) if isinstance(btn.get("class"), list) else [])
            if any(kw in classes.lower() for kw in ["copy", "clipboard", "toolbar", "header", "lang"]):
                btn.decompose()


def process_code_blocks(soup: BeautifulSoup) -> None:
    for pre in soup.find_all("pre"):
        if not isinstance(pre, Tag):
            continue
        # Remove UI chrome inside the pre
        _remove_ui_elements(pre)

        code = pre.find("code")
        if not code or not isinstance(code, Tag):
            # Wrap bare pre content in code
            text = pre.get_text()
            pre.clear()
            new_code = soup.new_tag("code")
            new_code.string = _normalize_code(text)
            pre.append(new_code)
            code = new_code

        lang = _detect_language(code) or _detect_language(pre)
        if lang:
            code["data-lang"] = lang

        text = code.get_text()
        code.clear()
        code.string = _normalize_code(text)

    # Also handle inline code that has white-space:pre style → wrap in pre
    for code in soup.find_all("code"):
        if not isinstance(code, Tag):
            continue
        if code.parent and code.parent.name == "pre":
            continue
        style = str(code.get("style", "") or "")
        if "white-space" in style and "pre" in style:
            pre = soup.new_tag("pre")
            code.replace_with(pre)
            pre.append(code)
