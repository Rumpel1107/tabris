import inspect
import json
import logging

logger = logging.getLogger("core.conversation")


JSON_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}

def _is_of_type(value, declared_type):
    expected = JSON_TYPES.get(declared_type, declared_type if isinstance(declared_type, type) else None)
    if expected is None:
        return True
    # in Python a boolean is an integer; in a tool's declaration it is not
    return isinstance(value, expected) and (expected is bool or not isinstance(value, bool))

def _checked_arguments(tool_call, executor, tools):
    """The arguments a call may run with, or the reason it cannot run: a model writes them, so code checks them."""
    args = tool_call.function.arguments
    if not isinstance(args, dict):
        try:
            args = json.loads(args or "{}")
        except (json.JSONDecodeError, TypeError):
            args = None
    if not isinstance(args, dict):
        return None, "its arguments were not a JSON object"
    name = tool_call.function.name
    declared = {
        key: spec.get("type")
        for tool in tools if tool["function"]["name"] == name
        for key, spec in tool["function"].get("parameters", {}).get("properties", {}).items()
    }
    signature = inspect.signature(executor)
    parameters = signature.parameters.values()
    default_types = {
        parameter.name: type(parameter.default)
        for parameter in parameters
        if parameter.default is not inspect.Parameter.empty and parameter.default is not None
    }
    null_defaults = {parameter.name for parameter in parameters if parameter.default is None}
    named = {p.name for p in parameters if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)}
    # what the tool declares reaches only an executor that can take it, by name or through its **kwargs
    takes_any = any(p.kind is p.VAR_KEYWORD for p in parameters)
    kept = {
        key: value for key, value in args.items()
        if (key in named or (takes_any and key in declared)) and not (key in null_defaults and value is None)
    }
    dropped = len(args) - len(kept) - sum(key in null_defaults and value is None for key, value in args.items())
    if dropped:
        # the count, never the names: what a model writes is not this project's text
        logger.info(f"tools: {name} was sent {dropped} argument(s) it does not take, dropped")
    try:
        signature.bind(**kept)
    except TypeError:
        return None, "a required argument is missing"
    if not all(
        _is_of_type(value, declared.get(key) or default_types.get(key))
        for key, value in kept.items()
    ):
        return None, "an argument is not of the type the tool declares"
    return kept, None
