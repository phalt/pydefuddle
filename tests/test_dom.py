import pytest

from pydefuddle.dom import SelectorError, parse_document


def body(html: str):
    return parse_document(html).body


@pytest.mark.parametrize(
    ("selector", "ids"),
    [
        ("p", "abc"),
        ("div > p", "ab"),
        ("p + p, #c", "bc"),
        ("p ~ p:not(.x)", ""),
        (".x.y", "b"),
        ('[data-k="V" i]', "a"),
        ('[data-k^="v"]', "a"),
        ('[type="Text"]', "a"),  # HTML ignores case in the values of some attributes
        ("p:has(> b)", "c"),
        ("p:nth-of-type(2)", "b"),
        ("p:first-child, p:last-child", "abc"),
    ],
)
def test_selectors(selector: str, ids: str):
    root = body(
        '<div><p id=a data-k=v type=TEXT>1</p><p id=b class="x y">2</p></div><section><p id=c><b>3</b></p></section>'
    )
    assert "".join(el.id for el in root.query_selector_all(selector)) == ids


@pytest.mark.parametrize("selector", ["", "p >", "[a", "p:unknown", ":not("])
def test_invalid_selector(selector: str):
    with pytest.raises(SelectorError):
        body("").query_selector(selector)


def test_scope_is_the_queried_element():
    div = body("<div><p>1<p>2</div>").first_element_child
    assert len(div.query_selector_all(":scope > p")) == 2


def test_moving_nodes_keeps_links_consistent():
    root = body("<a></a><b></b><i></i>")
    a, b, i = root.children
    root.insert_before(i, a)
    b.replace_with("x", a)
    assert root.inner_html == "<i></i>x<a></a>"
    assert [n.node_name for n in root.child_nodes] == ["I", "#text", "A"]
    assert root.last_child is a and a.next_sibling is None and b.parent_node is None


def test_an_element_cannot_contain_itself():
    root = body("<div><p></p></div>")
    div = root.first_element_child
    with pytest.raises(ValueError):
        div.first_element_child.append_child(div)


def test_deep_nesting_does_not_overflow():
    root = body("<div>" * 400 + "x" + "</div>" * 400)
    assert root.clone_node(True).inner_html == root.inner_html


@pytest.mark.parametrize(("doctype", "matches"), [("", 1), ("<!DOCTYPE html>", 0)])
def test_class_case_is_ignored_only_without_a_doctype(doctype: str, matches: int):
    document = parse_document(f'{doctype}<p class="Article-Body"></p>').clone_node(True)
    assert len(document.query_selector_all(".article-body")) == matches
