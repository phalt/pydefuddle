"""Port of upstream ``src/elements/math.base.ts``."""

import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from pydefuddle._js import decode_uri_component, js_re, trim
from pydefuddle.dom import Document, Element, Node, Text
from pydefuddle.elements._rule import ElementRule
from pydefuddle.utils.dom import parse_html, transfer_content

LOOKS_LIKE_LATEX_RE = js_re(r"/\\[a-zA-Z]{2,}/")

_MATHML_XMLNS = "http://www.w3.org/1998/Math/MathML"

# Renders LaTeX to a ``<math>`` element, or returns ``None`` when it cannot.
LatexToMathML = Callable[[str, bool, Document], "Element | None"]


@dataclass(frozen=True)
class MathData:
    mathml: str
    latex: str | None
    is_block: bool


# MathJax v3 with CHTML output can leave only an ``mjx-*`` render tree in the page. The tree
# mirrors MathML: ``mjx-mi`` is ``mi`` and so on, ``mjx-c`` holds the glyphs, and the rest is layout.

# Function application, invisible times, invisible separator and invisible plus
_INVISIBLE_MATH_CHARS = js_re(r"/[\u2061\u2062\u2063\u2064]/g")
_MJX_TOKEN_TAGS = frozenset(["mi", "mo", "mn", "mtext", "ms", "mspace", "mglyph"])
_MJX_STRUCTURAL_TAGS = frozenset(
    ["mrow", "mstyle", "mpadded", "mphantom", "menclose", "merror", "mtable", "mtr", "mtd", "mlabeledtr"]
)
_MJX_DROP_TAGS = frozenset(["mjx-nstrut", "mjx-dstrut", "mjx-strut", "mjx-line", "mjx-spacer", "mjx-break", "mjx-mark"])


def _normalize_math_glyphs(text: str) -> str:
    # NFKC turns the mathematical alphanumeric symbols into plain letters.
    return _INVISIBLE_MATH_CHARS.replace(unicodedata.normalize("NFKC", text), "")


def _direct_child(node: Element, tag: str) -> Element | None:
    return next((c for c in node.children if c.tag_name.lower() == tag), None)


def _flatten_mjx_children(node: Element | None, doc: Document, skip: Element | None = None) -> list[Node]:
    if node is None:
        return []
    return [part for child in node.children if child is not skip for part in _convert_mjx_node(child, doc)]


def _build_el(name: str, children: list[Node], doc: Document) -> Element:
    el = doc.create_element(name)
    for child in children:
        el.append_child(child)
    return el


def _wrap_parts(parts: list[Node], doc: Document) -> Node:
    """MathML scripts and fractions expect exactly one node per slot."""
    return parts[0] if len(parts) == 1 else _build_el("mrow", parts, doc)


def _convert_mjx_node(node: Element, doc: Document) -> list[Node]:
    tag = node.tag_name.lower()

    if tag == "mjx-c":
        text = _normalize_math_glyphs(node.text_content)
        return [doc.create_text_node(text)] if text else []
    if tag in _MJX_DROP_TAGS or not tag.startswith("mjx-"):
        return []

    name = tag[4:]
    if name in _MJX_TOKEN_TAGS:
        text = _normalize_math_glyphs(node.text_content)
        if not text and name != "mspace":
            return []
        el = doc.create_element(name)
        el.text_content = text
        return [el]
    if name in _MJX_STRUCTURAL_TAGS:
        return [_build_el(name, _flatten_mjx_children(node, doc), doc)]

    def slot(source: Element | None, skip: Element | None = None) -> Node:
        return _wrap_parts(_flatten_mjx_children(source, doc, skip), doc)

    if name == "mfrac":
        parts = [slot(node.query_selector("mjx-num")), slot(node.query_selector("mjx-den"))]
        return [_build_el(name, parts, doc)]
    if name == "msqrt":
        # mjx-surd holds the root glyph, which is implicit in MathML.
        box = node.query_selector("mjx-box")
        return [_build_el(name, _flatten_mjx_children(node if box is None else box, doc), doc)]
    if name in ("msub", "msup"):
        script = _direct_child(node, "mjx-script")
        return [_build_el(name, [slot(node, script), slot(script)], doc)]
    if name == "msubsup":
        script = _direct_child(node, "mjx-script")
        base = slot(node, script)
        # CHTML stacks the superscript first. MathML wants the subscript first.
        parts = _flatten_mjx_children(script, doc)
        sub = parts[-1] if parts else doc.create_element("mrow")
        sup = parts[0] if len(parts) > 1 else doc.create_element("mrow")
        return [_build_el(name, [base, sub, sup], doc)]
    if name in ("munder", "mover", "munderover"):
        parts = [slot(node.query_selector("mjx-base"))]
        if name != "mover":
            parts.append(slot(node.query_selector("mjx-under")))
        if name != "munder":
            parts.append(slot(node.query_selector("mjx-over")))
        return [_build_el(name, parts, doc)]
    return _flatten_mjx_children(node, doc)


def reconstruct_mathml_from_mjx(mjx_math: Element, doc: Document) -> MathData | None:
    """Rebuild ``<math>`` from a MathJax CHTML tree. ``None`` for an unrendered placeholder."""
    math = doc.create_element("math")
    math.set_attribute("xmlns", _MATHML_XMLNS)
    for node in _flatten_mjx_children(mjx_math, doc):
        math.append_child(node)
    if not math.has_child_nodes():
        return None
    is_block = mjx_math.get_attribute("display") == "true"
    if is_block:
        math.set_attribute("display", "block")
    return MathData(math.outer_html, None, is_block)


def _flatten_tagged_equation_tables(math_el: Element) -> None:
    r"""Turn a single equation with a ``\tag`` back into an inline expression.

    MathJax renders it as a table with one ``mlabeledtr`` row. MathML Core dropped that element,
    and the LaTeX conversion would wrap the label and the equation in a matrix.
    """
    doc = math_el.owner_document
    if doc is None:
        return
    for table in math_el.query_selector_all("mtable"):
        rows = [c for c in table.children if c.tag_name.lower() in ("mtr", "mlabeledtr")]
        if len(rows) != 1 or rows[0].tag_name.lower() != "mlabeledtr":
            continue
        cells = [c for c in rows[0].children if c.tag_name.lower() == "mtd"]
        if len(cells) < 2:
            continue
        label_cell, *content_cells = cells
        replacement = doc.create_element("mrow")
        for cell in content_cells:
            replacement.append(*cell.child_nodes)
        if label_cell.has_child_nodes():
            spacer = doc.create_element("mspace")
            spacer.set_attribute("width", "2em")
            replacement.append(spacer, *label_cell.child_nodes)
        table.replace_with(replacement)


def _math_data_from_mathml(math_el: Element, is_block: bool) -> MathData:
    clone = math_el.clone_node(True)
    assert isinstance(clone, Element)
    _flatten_tagged_equation_tables(clone)
    return MathData(clone.outer_html, math_el.get_attribute("alttext") or None, is_block)


def get_mathml_from_element(el: Element) -> MathData | None:
    if el.tag_name.lower() == "math":
        return _math_data_from_mathml(el, el.get_attribute("display") == "block")

    data_mathml = el.get_attribute("data-mathml")
    if data_mathml:
        math_el = parse_html(el.owner_document, data_mathml).query_selector("math")
        if math_el is not None:
            return _math_data_from_mathml(math_el, math_el.get_attribute("display") == "block")

    assistive = el.query_selector(".MJX_Assistive_MathML, mjx-assistive-mml")
    if assistive is not None:
        math_el = assistive.query_selector("math")
        if math_el is not None:
            is_block = "block" in (math_el.get_attribute("display"), assistive.get_attribute("display"))
            return _math_data_from_mathml(math_el, is_block)

    katex = el.query_selector(".katex-mathml math")
    if katex is not None:
        return MathData(_math_data_from_mathml(katex, False).mathml, None, False)

    mjx_math = el if el.tag_name.lower() == "mjx-math" else el.query_selector("mjx-math")
    if mjx_math is not None:
        return reconstruct_mathml_from_mjx(mjx_math, el.owner_document or Document())
    return None


_WORDPRESS_LATEX = js_re(r"/latex\.php\?latex=([^&]+)/")
_TEX_ANNOTATION = 'annotation[encoding="application/x-tex"]'
_TEX_SCRIPT = 'script[type="math/tex"], script[type="math/tex; mode=display"]'


def get_basic_latex_from_element(el: Element) -> str | None:
    """The LaTeX that the page states. Raises ``ValueError`` for a malformed WordPress image URL."""
    latex = el.get_attribute("data-latex") or el.get_attribute("data-math")
    if latex:
        return latex
    parent = el.parent_element
    if parent is not None and parent.class_list.contains("hurmet-tex"):
        entry = parent.get_attribute("data-entry")
        if entry:
            return entry

    tag = el.tag_name.lower()
    if tag == "img" and el.class_list.contains("latex"):
        alt = el.get_attribute("alt")
        if alt:
            return alt
        m = _WORDPRESS_LATEX.match(el.get_attribute("src") or "")
        if m:
            return decode_uri_component(m[1]).replace("+", " ").replace("%5C", "\\")

    annotation = el.query_selector(_TEX_ANNOTATION)
    if annotation is not None and annotation.text_content:
        return trim(annotation.text_content)
    if el.matches(".katex"):
        annotation = el.query_selector(f".katex-mathml {_TEX_ANNOTATION}")
        if annotation is not None and annotation.text_content:
            return trim(annotation.text_content)

    if el.matches(_TEX_SCRIPT):
        return trim(el.text_content) or None
    if parent is not None:
        script = parent.query_selector(_TEX_SCRIPT)
        if script is not None:
            return trim(script.text_content) or None

    # Only <math> has clean text. Other containers repeat the formula.
    text = trim(el.text_content) if tag == "math" else ""
    return text or el.get_attribute("alt") or None


def is_block_display(el: Element) -> bool:
    if el.get_attribute("display") == "block":
        return True
    class_names = el.class_name.lower()
    if "display" in class_names or "block" in class_names:
        return True
    if el.closest('.katex-display, .MathJax_Display, [data-display="block"]') is not None:
        return True
    previous = el.previous_element_sibling
    if previous is not None and previous.tag_name.lower() == "p":
        return True
    if el.matches(".katex"):
        return False
    if el.has_attribute("display"):
        return el.get_attribute("display") == "true"
    if el.matches('script[type="math/tex; mode=display"]'):
        return True
    container = el.closest("[display]")
    return container is not None and container.get_attribute("display") == "true"


# A cheap check to run before the full MATH_SELECTORS scan. It must stay a subset of them.
MATH_FAST_CHECK = 'math, mjx-container, .MathJax, .katex, img.latex, [data-math], [data-latex], script[type^="math/"]'

MATH_SELECTORS = ",".join(
    [
        # WordPress
        'img.latex[src*="latex.php"]',
        # MathJax v2 and v3
        "span.MathJax",
        "mjx-container",
        'script[type="math/tex"]',
        'script[type="math/tex; mode=display"]',
        '.MathJax_Preview + script[type="math/tex"]',
        ".MathJax_Display",
        ".MathJax_SVG",
        ".MathJax_MathML",
        # MediaWiki
        ".mwe-math-element",
        ".mwe-math-fallback-image-inline",
        ".mwe-math-fallback-image-display",
        ".mwe-math-mathml-inline",
        ".mwe-math-mathml-display",
        # KaTeX
        ".katex",
        ".katex-display",
        ".katex-mathml",
        ".katex-html",
        "[data-katex]",
        'script[type="math/katex"]',
        # Others
        "math",
        "[data-math]",
        "[data-latex]",
        "[data-tex]",
        'script[type^="math/"]',
        _TEX_ANNOTATION,
    ]
)

# Query parameters of LaTeX rendering services. ``chl`` is Google Charts.
_LATEX_PARAMS = [js_re(rf"[?&]{param}=([^&#]+)", "i") for param in ("latex", "chl", "tex", "eq", "math")]
_QUERY_STRING = js_re(r"/\?([^#]+)/")
_ENCODED_BACKSLASH = js_re(r"/%5[Cc]/")


def extract_latex_from_image_src(src: str) -> str | None:
    """LaTeX in the URL of an image from any rendering service."""
    candidates = [m[1] for m in (param.match(src) for param in _LATEX_PARAMS) if m]
    query = _QUERY_STRING.match(src)
    if query:
        candidates.append(query[1])
    segments = src.split("?")[0].split("/")
    candidates.extend(s for s in reversed(segments) if _ENCODED_BACKSLASH.test(s))
    return next(filter(None, map(_decode_latex, candidates)), None)


def _decode_latex(raw: str) -> str | None:
    try:
        decoded = decode_uri_component(raw.replace("+", " "))
    except ValueError:
        return None
    return decoded if LOOKS_LIKE_LATEX_RE.test(decoded) else None


_MATHJAX_CONFIG = js_re(r"/MathJax\s*[.=]/")
_KATEX = js_re(r"/katex/i")


def _has_math_library(doc: Document) -> bool:
    for script in doc.query_selector_all("script[src]"):
        src = (script.get_attribute("src") or "").lower()
        if "mathjax" in src or "katex" in src:
            return True
    texts = [script.text_content for script in doc.query_selector_all("script:not([src])")]
    return any(_MATHJAX_CONFIG.test(text) or _KATEX.test(text) for text in texts)


# Longer delimiters come first: $$...$$, \[...\], $...$, \(...\)
_LATEX_DELIMITERS = js_re(r"/\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\$([^\s$][^$]*[^\s$]|[^\s$])\$|\\\(([\s\S]+?)\\\)/g")
_LATEX_SYNTAX = js_re(r"/\\[a-zA-Z]|[_^{}]/")
_RAW_LATEX_SKIP_TAGS = frozenset(["PRE", "CODE", "SCRIPT", "STYLE", "MATH", "SVG", "TEXTAREA"])


def _raw_latex_text_nodes(root: Node) -> list[Text]:
    out: list[Text] = []
    stack = [root]
    while stack:
        node = stack.pop()
        if isinstance(node, Text):
            out.append(node)
        elif not (isinstance(node, Element) and node.tag_name in _RAW_LATEX_SKIP_TAGS):
            stack.extend(reversed(node.child_nodes))
    return out


def wrap_raw_latex_delimiters(element: Element, doc: Document) -> None:
    r"""Wrap raw LaTeX such as ``$...$`` or ``\(...\)`` in ``<math>`` elements.

    Does nothing on pages without a math library, where ``$`` is probably currency, and on pages
    with rendered math.
    """
    if not _has_math_library(doc) or element.query_selector(MATH_FAST_CHECK) is not None:
        return

    for text_node in _raw_latex_text_nodes(element):
        text = text_node.data
        # Plain text, or a pair of LaTeX and whether it is a block
        parts: list[str | tuple[str, bool]] = []
        last_index = 0
        for m in _LATEX_DELIMITERS.finditer(text):
            latex = trim(m[m.lastindex or 0])
            # A dollar sign can be currency. A backslash delimiter can't.
            if m.lastindex in (1, 3) and not _LATEX_SYNTAX.test(latex):
                continue
            if last_index < m.start():
                parts.append(text[last_index : m.start()])
            parts.append((latex, m.lastindex in (1, 2)))
            last_index = m.end()
        if not parts:
            continue
        if last_index < len(text):
            parts.append(text[last_index:])

        # A block needs a paragraph of its own.
        siblings = text_node.parent_element.child_nodes if text_node.parent_element is not None else []
        force_inline = any(isinstance(p, str) and trim(p) for p in parts) or any(
            n is not text_node and (isinstance(n, Element) or (isinstance(n, Text) and trim(n.data))) for n in siblings
        )
        nodes: list[Node | str] = []
        for part in parts:
            if isinstance(part, str):
                nodes.append(part)
                continue
            latex, is_block = part
            math_el = doc.create_element("math")
            math_el.set_attribute("xmlns", _MATHML_XMLNS)
            math_el.set_attribute("display", "block" if is_block and not force_inline else "inline")
            math_el.set_attribute("data-latex", latex)
            math_el.text_content = latex
            nodes.append(math_el)
        text_node.replace_with(*nodes)


def create_math_element(
    math_data: MathData | None,
    latex: str | None,
    is_block: bool,
    doc: Document,
    latex_to_mathml: LatexToMathML | None = None,
) -> Element:
    el = doc.create_element("math")
    el.set_attribute("xmlns", _MATHML_XMLNS)
    el.set_attribute("display", "block" if is_block else "inline")
    el.set_attribute("data-latex", latex or "")
    # First try to use existing MathML content.
    if math_data is not None and math_data.mathml:
        math_content = parse_html(doc, math_data.mathml).query_selector("math")
        if math_content is not None:
            transfer_content(math_content, el)
    # With no MathML but some LaTeX, render it when possible and keep it as text otherwise.
    elif latex:
        math_content = latex_to_mathml(latex, is_block, doc) if latex_to_mathml is not None else None
        if math_content is not None:
            transfer_content(math_content, el)
        else:
            el.text_content = latex
    return el


_MATH_SCRIPT_CLEANUP_SELECTOR = (
    'script[type^="math/"], .MathJax_Preview, script[type="text/javascript"][src*="mathjax"], '
    'script[type="text/javascript"][src*="katex"]'
)


def create_math_rules(
    get_latex: Callable[[Element], str | None], latex_to_mathml: LatexToMathML | None = None
) -> list[ElementRule]:
    def transform(el: Element, doc: Document) -> Element:
        math_data = get_mathml_from_element(el)
        math_el = create_math_element(
            math_data, get_latex(el), is_block_display(el), el.owner_document or doc, latex_to_mathml
        )
        # The caller replaces a math script. Its siblings are formulas still to be processed.
        if el.parent_element is not None and not el.matches('script[type^="math/"]'):
            for script in el.parent_element.query_selector_all(_MATH_SCRIPT_CLEANUP_SELECTOR):
                script.remove()
        return math_el

    return [ElementRule(MATH_SELECTORS, "math", transform, fast_check=MATH_FAST_CHECK)]
