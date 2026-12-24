"""Port of upstream ``src/utils/code-fences.ts``."""

from collections.abc import Callable

from pydefuddle._js import js_re, trim

# A fence delimiter, after any blockquote markers and list indentation.
_FENCE_LINE = js_re(r"/^(?:[ \t]*>)*[ \t]*(`{3,}|~{3,})(.*)$/")


def fenced_lines(lines: list[str]) -> list[bool]:
    """Mark the lines that belong to fenced code blocks, delimiters included."""
    open_fence: str | None = None
    out = []
    for line in lines:
        m = _FENCE_LINE.match(line)
        if open_fence is None:
            # A backtick fence's info string can't hold a backtick, so "```a```" is inline code.
            if m and not (m[1][0] == "`" and "`" in m[2]):
                open_fence = m[1]
            out.append(open_fence is not None)
            continue
        if m and m[1][0] == open_fence[0] and len(m[1]) >= len(open_fence) and not trim(m[2]):
            open_fence = None
        out.append(True)
    return out


def transform_outside_code_fences(markdown: str, transform: Callable[[str], str]) -> str:
    """Apply ``transform`` to a Markdown document without changing its fenced code blocks."""
    lines = markdown.split("\n")
    in_fence = fenced_lines(lines)
    if True not in in_fence:
        return transform(markdown)

    marker = "\ue000"
    while marker in markdown:
        marker += "\ue000"

    blocks: list[str] = []
    outside: list[str] = []
    i = 0
    while i < len(lines):
        if not in_fence[i]:
            outside.append(lines[i])
            i += 1
            continue
        start = i
        while i < len(lines) and in_fence[i]:
            i += 1
        outside.append(f"{marker}{len(blocks)}{marker}")
        blocks.append("\n".join(lines[start:i]))

    placeholder = js_re(f"^{marker}(\\d+){marker}$", "")
    out = []
    for line in transform("\n".join(outside)).split("\n"):
        m = placeholder.match(line)
        out.append(blocks[int(m[1])] if m else line)
    return "\n".join(out)
