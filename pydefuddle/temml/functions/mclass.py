"""Port of upstream temml's ``src/functions/mclass.js``."""

from typing import Any

from pydefuddle._js import js_re
from pydefuddle.temml import build_mathml as mml
from pydefuddle.temml import mathml_tree, utils
from pydefuddle.temml._nodes import Node, prop
from pydefuddle.temml.define import define_function, ordargument
from pydefuddle.temml.functions.arrow import padding
from pydefuddle.temml.symbols import symbols
from pydefuddle.temml.utils import js_truthy

_TEXT_ATOM_TYPES = ["text", "textord", "mathord", "atom"]
_LATIN = js_re(r"/[A-Za-z]/")


def _mathml_builder(group: Any, style: Any) -> Any:
    inner = mml.build_expression(group.body, style)

    if group.mclass == "minner":
        return mathml_tree.MathNode("mpadded", inner)
    if group.mclass == "mord":
        if group.isCharacterBox or inner[0].type == "mathord":
            node = inner[0]
            node.type = "mi"
            if len(node.children) == 1 and prop(node.children[0], "text") == "∇":
                node.set_attribute("mathvariant", "normal")
        else:
            node = mathml_tree.MathNode("mi", inner)
        return node

    if group.mustPromote:
        node = inner[0]
        node.type = "mo"
        if group.isCharacterBox and group.body[0].text and _LATIN.test(group.body[0].text):
            node.set_attribute("mathvariant", "italic")
    else:
        node = mathml_tree.MathNode("mrow", inner)

    # Set spacing based on the most likely adjacent atom type. See TeXbook p170.
    do_spacing = style.level < 2  # Operator spacing is zero inside a (sub|super)script.
    if node.type == "mrow":
        if do_spacing:
            if group.mclass == "mbin":
                node.children.insert(0, padding(0.2222))  # medium space
                node.children.append(padding(0.2222))
            elif group.mclass == "mrel":
                node.children.insert(0, padding(0.2778))  # thickspace
                node.children.append(padding(0.2778))
            elif group.mclass == "mpunct":
                node.children.append(padding(0.1667))
            elif group.mclass == "minner":
                node.children.insert(0, padding(0.0556))  # 1 mu is the most likely option
                node.children.append(padding(0.0556))
    else:
        if group.mclass == "mbin":
            node.attributes["lspace"] = "0.2222em" if do_spacing else "0"  # medium space
            node.attributes["rspace"] = "0.2222em" if do_spacing else "0"
        elif group.mclass == "mrel":
            node.attributes["lspace"] = "0.2778em" if do_spacing else "0"  # thickspace
            node.attributes["rspace"] = "0.2778em" if do_spacing else "0"
        elif group.mclass == "mpunct":
            node.attributes["lspace"] = "0em"
            node.attributes["rspace"] = "0.1667em" if do_spacing else "0"
        elif group.mclass in ("mopen", "mclose"):
            node.attributes["lspace"] = "0em"
            node.attributes["rspace"] = "0em"
        elif group.mclass == "minner" and do_spacing:
            node.attributes["lspace"] = "0.0556em"  # 1 mu is the most likely option
            node.attributes["width"] = "+0.1111em"

    if group.mclass not in ("mopen", "mclose"):
        node.attributes.pop("stretchy", None)
        node.attributes.pop("form", None)
    return node


def _handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    func_name = context.funcName
    body = args[0]
    is_character_box = utils.is_character_box(body)
    # Wrapping a <mo> around a <mi> or <mord> would be invalid MathML, so in that case promote
    # the text contents of the body to the parent instead.
    must_promote = True
    mord = Node(type="mathord", text="", mode=parser.mode)
    arr = body.body if js_truthy(body.body) else [body]
    for arg in arr:
        if arg.type in _TEXT_ATOM_TYPES:
            entry = symbols()[parser.mode].get(arg.text)
            if entry:
                mord.text += entry["replace"]
            elif arg.text:
                mord.text += arg.text
            elif js_truthy(arg.body):
                for e in arg.body:
                    mord.text += e.text
        else:
            must_promote = False
            break
    if must_promote and func_name == "\\mathord" and mord.type == "mathord" and len(mord.text) > 1:
        return mord
    return Node(
        type="mclass",
        mode=parser.mode,
        mclass="m" + func_name[5:],
        body=ordargument(mord if must_promote else body),
        isCharacterBox=is_character_box,
        mustPromote=must_promote,
    )


# Math class commands except \mathop
define_function(
    ["\\mathord", "\\mathbin", "\\mathrel", "\\mathopen", "\\mathclose", "\\mathpunct", "\\mathinner"],
    {"numArgs": 1, "primitive": True},
    _handler,
    _mathml_builder,
    "mclass",
)


def length_of(arg: Any) -> int | None:
    body = prop(arg, "body")
    return len(body) if isinstance(body, list) else None


def binrel_class(arg: Any) -> str:
    """\\binrel@ spacing varies with the atom type of its argument, so detect that type."""
    atom = arg.body[0] if arg.type == "ordgroup" and length_of(arg) == 1 else arg
    if atom.type == "atom":
        # BIN args are sometimes changed to OPEN, so check the original family.
        first = arg.body[0] if (length_of(arg) or 0) > 0 else None
        entry = symbols()["math"].get(first.text) if first is not None and first.text else None
        family = entry["group"] if entry else atom.family
        if family in ("bin", "rel"):
            return "m" + family
        return "mord"
    return "mord"


def _binrel_handler(context: Any, args: list, opt_args: list) -> Node:
    return Node(
        type="mclass",
        mode=context.parser.mode,
        mclass=binrel_class(args[0]),
        body=ordargument(args[1]),
        isCharacterBox=utils.is_character_box(args[1]),
    )


# \@binrel{x}{y} renders like y but as mbin/mrel/mord if x is mbin/mrel/mord.
define_function(["\\@binrel"], {"numArgs": 2}, _binrel_handler, None, "mclass")


def _stack_handler(context: Any, args: list, opt_args: list) -> Node:
    func_name = context.funcName
    base_arg = args[1]
    shifted_arg = args[0]

    if func_name != "\\stackrel":
        mclass = binrel_class(base_arg)  # LaTeX applies \binrel spacing to \overset and \underset
    else:
        mclass = "mrel"

    base_type = "op" if mclass in ("mrel", "mbin") else "ordgroup"

    base_op = Node(
        type=base_type,
        mode=base_arg.mode,
        limits=True,
        alwaysHandleSupSub=True,
        parentIsSupSub=False,
        symbol=False,
        suppressBaseShift=func_name != "\\stackrel",
        body=ordargument(base_arg),
    )

    return Node(
        type="supsub",
        mode=shifted_arg.mode,
        stack=True,
        base=base_op,
        sup=None if func_name == "\\underset" else shifted_arg,
        sub=shifted_arg if func_name == "\\underset" else None,
    )


# Build a relation or stacked op by placing one symbol on top of another
define_function(["\\stackrel", "\\overset", "\\underset"], {"numArgs": 2}, _stack_handler, _mathml_builder, "mclass")
