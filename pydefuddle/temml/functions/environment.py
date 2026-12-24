"""Port of upstream temml's ``src/functions/environment.js``, the environment delimiters."""

from typing import Any

from pydefuddle.temml._nodes import Args, Node
from pydefuddle.temml.define import ENVIRONMENTS, define_function
from pydefuddle.temml.errors import ParseError
from pydefuddle.temml.parse_node import assert_node_type


def _handler(context: Any, args: list, opt_args: list) -> Node:
    parser = context.parser
    name_group = args[0]
    if name_group.type != "ordgroup":
        raise ParseError("Invalid environment name", name_group)
    env_name = ""
    for item in name_group.body:
        env_name += assert_node_type(item, "textord").text

    if context.funcName == "\\begin":
        # begin...end is similar to left...right
        if env_name not in ENVIRONMENTS:
            raise ParseError("No such environment: " + env_name, name_group)
        # Build the environment object; its handlers read the arguments from the context.
        env = ENVIRONMENTS[env_name]
        env_args, env_opt_args = parser.parse_arguments("\\begin{" + env_name + "}", env)
        env_context = Node(mode=parser.mode, envName=env_name, parser=parser)
        result = env.handler(env_context, Args(env_args), Args(env_opt_args))
        parser.expect("\\end", False)
        end_name_token = parser.next_token
        end = assert_node_type(parser.parse_function(), "environment")
        if end.name != env_name:
            raise ParseError(f"Mismatch: \\begin{{{env_name}}} matched by \\end{{{end.name}}}", end_name_token)
        return result

    return Node(type="environment", mode=parser.mode, name=env_name, nameGroup=name_group)


define_function(["\\begin", "\\end"], {"numArgs": 1, "argTypes": ["text"]}, _handler, None, "environment")
