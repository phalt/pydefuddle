"""Random HTML for differential tests. The same seed gives the same document."""

import random
from collections.abc import Sequence

from pydefuddle.dom import Element, parse_document

_WORDS = (
    "alpha beta gamma delta [x] *star* _under_ `tick` 1. # - + > &lt; & a&lt;b &lt;video> &lt;a@b.c> \\ ~~~ === $5 $x$ "
    "caf\u00e9 \u65e5\u672c\u8a9e \U0001f600 don't \u201cquote\u201d | ! !! \u00a0 \ufeff 10% https://e.com/a_b"
).split(" ")
_URLS = [
    "https://e.com/a_(b)", "/rel?x=1&y=2", "#frag", "#fnref:1", "javascript:alert(1)", "https://e.com/a b",
    "data:image/png;base64,AA", "", "https://youtu.be/abc", "https://x.com/u/status/12", "mailto:a@b.c",
    "https://e.com/&copy;", "https://e.com/<x>",
]  # fmt: skip
_SPACES = ["", "", " ", "\n", "  \n ", "\t"]
_INLINE = "em i strong b code mark del s sup sub span a img br math kbd small button wbr input svg q".split()
_BLOCK = (
    "p p p div h1 h2 h3 ul ol blockquote pre table figure hr section callout footnotes details dl iframe video audio"
).split()


class HtmlGenerator:
    def __init__(self, seed: int):
        self._random = random.Random(seed)

    def document(self, blocks: int = 5) -> str:
        return "".join(self._block(3) + self._space() for _ in range(self._random.randint(1, blocks)))

    def page(self) -> str:
        """A page with enough structure and text to exercise content selection and removals."""
        r = self._random
        prose = [*_WORDS[:4], "lorem", "ipsum,", "dolor."]
        paragraphs = "".join(
            f"<p>{' '.join(r.choices(prose, k=r.randint(5, 60)))}</p>{self._block(2)}" for _ in range(r.randint(1, 8))
        )
        clutter = [
            '<nav><a href="/">Home</a><a href="/a">A</a></nav>',
            '<div class="share-buttons"><a href="/s">Share</a></div>',
            '<aside class="sidebar"><p>Side</p></aside>',
            '<div style="display:none">hidden words</div>',
            '<p class="byline">By Jane Doe | Mar 3, 2024 | 5 min read</p>',
            '<div class="related"><h3>Related posts</h3><ul><li><a href="/x">One</a></li></ul></div>',
            '<div class="newsletter">Subscribe to our newsletter</div>',
            "<footer><p>Copyright 2024</p></footer>",
        ]
        before, after = ("".join(r.sample(clutter, r.randint(0, 4))) for _ in range(2))
        wrapper = r.choice(["article", "main", "div", 'div class="post-content"', 'div id="content"', "section"])
        close = wrapper.split()[0]
        return (
            '<!DOCTYPE html><html lang="en"><head><title>A title | Site</title>'
            '<meta name="description" content="A description"><meta name="author" content="Jane Doe"></head>'
            f"<body>{before}<{wrapper}><h1>A title</h1>{paragraphs}</{close}>{after}</body></html>"
        )

    def mixed_page(self, sources: Sequence[str]) -> str:
        """Fragments of real pages in a new order, with some elements and attributes removed.

        This reaches rules through markup combinations that no fixture has.
        """
        r = self._random
        fragments = []
        for source in r.sample(sources, 3):
            document = parse_document(source)
            elements = [el for el in document.body.query_selector_all("*") if 40 < len(el.text_content) < 3000]
            for element in r.sample(elements, min(3, len(elements))):
                self._damage(element)
                fragments.append(element.outer_html)
        r.shuffle(fragments)
        filler = f"<p>{' '.join(r.choices(['lorem', 'ipsum,', 'dolor.'], k=r.randint(5, 80)))}</p>"
        wrapper = r.choice(["article", "main", "div", "body"])
        head = r.choice(["", "<!DOCTYPE html>"]) + "<html><head><title>T</title></head>"
        return f"{head}<body><{wrapper}>{filler.join(fragments)}</{wrapper}></body></html>"

    def _damage(self, root: Element) -> None:
        for element in root.query_selector_all("*"):
            if self._random.random() < 0.03:
                element.remove()
            elif self._random.random() < 0.05:
                for name in list(element.attributes):
                    if self._random.random() < 0.5:
                        element.remove_attribute(name)

    def _space(self) -> str:
        return self._random.choice(_SPACES)

    def _text(self) -> str:
        words = self._random.choices(_WORDS, k=self._random.randint(1, 5))
        return self._space() + " ".join(words) + self._space()

    def _phrasing(self, depth: int) -> str:
        parts = []
        for _ in range(self._random.randint(0, 4)):
            use_text = depth <= 0 or self._random.random() < 0.55
            parts.append(self._text() if use_text else self._inline(depth - 1))
        return "".join(parts)

    def _inline(self, depth: int) -> str:
        r = self._random
        tag = r.choice(_INLINE)
        if tag == "a":
            title = r.choice(["", ' title="a &quot;t&quot;\n"'])
            return f'<a href="{r.choice(_URLS)}"{title}>{self._phrasing(depth)}</a>'
        if tag == "img":
            widths = ' srcset="https://e.com/a,b.png 100w, https://e.com/c.png 900w"'
            srcset = r.choice(["", "", widths, ' srcset="/x 2x"'])
            return f'<img src="{r.choice(_URLS)}" alt="{r.choice(["", "alt [x]", "a<b"])}"{srcset}>'
        if tag in ("br", "wbr"):
            return f"<{tag}>"
        if tag == "input":
            return f'<input type="checkbox"{r.choice(["", " checked"])}>'
        if tag == "sup" and r.random() < 0.6:
            n = r.randint(1, 3)
            return f'<sup id="fnref:{n}"><a href="#fn:{n}">{n}</a></sup>'
        if tag == "svg":
            return '<svg viewBox="0 0 1 1" onload="x()"><linearGradient id="g"/><text>t</text></svg>'
        if tag == "math":
            return r.choice([
                '<math data-latex="x^2 < y"><msup><mi>x</mi><mn>2</mn></msup></math>',
                '<math display="block" alttext="a &amp; b \\\\ c"><mi>a</mi></math>',
                "<math><mfrac><mi>a</mi><mn>2</mn></mfrac></math>",
                '<span class="katex"><span class="katex-mathml"><math><annotation encoding="application/x-tex">'
                "e=mc^2</annotation></math></span></span>",
            ])  # fmt: skip
        return f"<{tag}>{self._phrasing(depth)}</{tag}>"

    def _block(self, depth: int) -> str:
        r = self._random
        if depth <= 0:
            return f"<p>{self._phrasing(1)}</p>"
        tag = r.choice(_BLOCK)
        if tag == "hr":
            return "<hr>"
        if tag in ("ul", "ol"):
            start = r.choice(["", "", ' start="3"', ' start="x"']) if tag == "ol" else ""
            items = "".join(self._list_item(depth) for _ in range(r.randint(1, 4)))
            return f"<{tag}{start}>{items}</{tag}>"
        if tag == "pre":
            code = r.choice(["a = 1\n\nb = `2`", "```\nx\n```", "  indented\n\ttab &lt;b&gt;", ""])
            language = r.choice(["", ' class="language-py"', ' data-lang="js"'])
            return f"<pre><code{language}>{code}</code></pre>" if r.random() < 0.8 else f"<pre>{code}</pre>"
        if tag == "table":
            return self._table(depth)
        if tag == "figure":
            tag_text = r.choice(["", "", '<span class="ltx_tag_figure">Figure *1*: </span>'])
            caption = f"<figcaption>{tag_text}{self._phrasing(1)}</figcaption>" if r.random() < 0.7 else ""
            image = f'<img src="{r.choice(_URLS)}" alt="pic">'
            return f"<figure>{r.choice([image, f'<a href=/l>{image}</a>', self._block(depth - 1)])}{caption}</figure>"
        if tag == "callout":
            fold = r.choice(["", ' data-callout-fold="-"'])
            return (
                f'<div class="callout" data-callout="{r.choice(["note", "warning", "a b"])}"{fold}>'
                '<div class="callout-title"><div class="callout-title-inner">T *x*</div></div>'
                f'<div class="callout-content">{self._block(depth - 1)}</div></div>'
            )
        if tag == "footnotes":
            notes = "".join(
                f'<li id="fn:{n}">{self._phrasing(1)} <a href="#fnref:{n}">\u21a9\ufe0e</a></li>' for n in range(1, 4)
            )
            return f'<div id="footnotes"><ol>{notes}</ol></div>'
        if tag in ("iframe", "video", "audio"):
            return f'<{tag} src="{r.choice(_URLS)}" onplay="x()"></{tag}>'
        if tag == "details":
            return f"<details><summary>{self._text()}</summary>{self._block(depth - 1)}</details>"
        if tag == "dl":
            return f"<dl><dt>{self._phrasing(1)}</dt><dd>{self._phrasing(1)}</dd></dl>"
        if tag in ("p", "h1", "h2", "h3"):
            return f"<{tag}>{self._phrasing(2)}</{tag}>"
        inner = "".join(self._block(depth - 1) + self._space() for _ in range(r.randint(0, 3)))
        return f"<{tag}>{inner}</{tag}>"

    def _list_item(self, depth: int) -> str:
        r = self._random
        content = self._phrasing(2)
        if r.random() < 0.2:
            content = f'<input type="checkbox"{r.choice(["", " checked"])}> {content}'
        if r.random() < 0.35:
            content += self._block(depth - 1)
        return f"<li>{content}</li>{self._space()}"

    def _table(self, depth: int) -> str:
        r = self._random
        rows = []
        for i in range(r.randint(1, 4)):
            cell = "th" if i == 0 and r.random() < 0.7 else "td"
            cells = []
            for _ in range(r.randint(1, 4)):
                span = ' colspan="2"' if r.random() < 0.04 else ""
                inner = self._block(depth - 1) if r.random() < 0.12 else self._phrasing(1)
                cells.append(f"<{cell}{span}>{inner}</{cell}>")
            rows.append(f"<tr>{''.join(cells)}</tr>")
        caption = "<caption>Cap *x*</caption>" if r.random() < 0.15 else ""
        return f"<table>{caption}{''.join(rows)}</table>"
