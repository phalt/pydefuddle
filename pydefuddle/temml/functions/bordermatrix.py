"""Port of upstream temml's ``src/functions/bordermatrix.js``.

``\\bordermatrix`` comes from the TeXbook, pp 177 and 361; the optional argument from Herbert
Voss's Math mode, p 20.
"""

from typing import Any

from pydefuddle.temml._nodes import Args, Node
from pydefuddle.temml.define import ENVIRONMENTS, define_function


def _handler(context: Any, args: list, opt_args: list) -> Any:
    parser = context.parser
    func_name = context.funcName
    # Has the author defined custom delimiters?
    delimiters = ["(", ")"]  # default
    if func_name == "\\bordermatrix" and opt_args[0] and opt_args[0].body:
        body = opt_args[0].body
        if len(body) == 1 and body[0].type == "delimiter":
            delimiters = [body[0].left, body[0].right]
    # consume the opening brace
    parser.consume_spaces()
    parser.consume()

    # Pass control to the environment handler in the array module.
    env = ENVIRONMENTS["bordermatrix"]
    env_context = Node(mode=parser.mode, envName=func_name[1:], delimiters=delimiters, parser=parser)
    result = env.handler(env_context, Args(), Args())
    parser.expect("}", True)
    return result


define_function(
    ["\\bordermatrix", "\\matrix"],
    {"numArgs": 0, "numOptionalArgs": 1},
    _handler,
    None,
    "bordermatrix",
)
