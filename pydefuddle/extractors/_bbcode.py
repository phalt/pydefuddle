"""Port of upstream ``src/utils/bbcode.ts``: Steam and forum BBCode to HTML."""

import re

from pydefuddle._js import JsRegExp, Replacement, js_re
from pydefuddle.utils.dom import is_dangerous_url


def _link(m: re.Match[str]) -> str:
    href, text = m[1], m[2]
    return text if is_dangerous_url(href) else f'<a href="{href}">{text}</a>'


def _list(tag: str, item: JsRegExp) -> Replacement:
    return lambda m: f"<{tag}>{item.replace(m[1], '<li>$1</li>')}</{tag}>"


def _paragraph(m: re.Match[str]) -> str:
    return f"<p>{m[1].replace(chr(10), '<br>')}</p>"


# Core tags are the same across phpBB, vBulletin, MyBB, SMF, XenForo and Steam. The order matters.
_REPLACEMENTS: list[tuple[JsRegExp, Replacement]] = [
    (js_re(r"/\[h1\]([\s\S]*?)\[\/h1\]/gi"), "<h1>$1</h1>"),
    (js_re(r"/\[h2\]([\s\S]*?)\[\/h2\]/gi"), "<h2>$1</h2>"),
    (js_re(r"/\[h3\]([\s\S]*?)\[\/h3\]/gi"), "<h3>$1</h3>"),
    (js_re(r"/\[b\]([\s\S]*?)\[\/b\]/gi"), "<strong>$1</strong>"),
    (js_re(r"/\[i\]([\s\S]*?)\[\/i\]/gi"), "<em>$1</em>"),
    (js_re(r"/\[u\]([\s\S]*?)\[\/u\]/gi"), "<u>$1</u>"),
    (js_re(r"/\[s\]([\s\S]*?)\[\/s\]/gi"), "<s>$1</s>"),
    (js_re("/\\[url=[\"']?([^\"'\\]]+)[\"']?\\]([\\s\\S]*?)\\[\\/url\\]/gi"), _link),
    (js_re(r"/\[img\]([\s\S]*?)\[\/img\]/gi"), '<img src="$1">'),
    # Steam: [previewyoutube="videoId;full"][/previewyoutube]
    (
        js_re("/\\[previewyoutube=[\"']?([^;'\"]+)[^\"'\\]]*[\"']?\\]\\[\\/previewyoutube\\]/gi"),
        '<img src="https://www.youtube.com/watch?v=$1">',
    ),
    (
        js_re(r"/\[list\]([\s\S]*?)\[\/list\]/gi"),
        _list("ul", js_re(r"/\[\*\]([\s\S]*?)(?=\[\*\]|\[\/list\]|$)/gi")),
    ),
    (
        js_re(r"/\[olist\]([\s\S]*?)\[\/olist\]/gi"),
        _list("ol", js_re(r"/\[\*\]([\s\S]*?)(?=\[\*\]|\[\/olist\]|$)/gi")),
    ),
    (js_re(r"/\[quote(?:=[^\]]+)?\]([\s\S]*?)\[\/quote\]/gi"), "<blockquote>$1</blockquote>"),
    (js_re(r"/\[code\]([\s\S]*?)\[\/code\]/gi"), "<pre><code>$1</code></pre>"),
    (js_re(r"/\[spoiler\]([\s\S]*?)\[\/spoiler\]/gi"), "<details><summary>Spoiler</summary>$1</details>"),
    (js_re(r"/\[p\]([\s\S]*?)\[\/p\]/gi"), _paragraph),
    # Newlines outside a [p] tag, then any BBCode tag left over.
    (js_re(r"/\n/g"), "<br>"),
    (js_re(r"/\[[^\]]+\]/g"), ""),
]


def bbcode_to_html(bbcode: str) -> str:
    html = bbcode
    for pattern, replacement in _REPLACEMENTS:
        html = pattern.replace(html, replacement)
    return html
