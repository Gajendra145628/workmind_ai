"""Turn a Pydantic arguments model into a compact JSON schema for model function calling.

Pydantic's schemas use `$ref`/`$defs`, titles and `anyOf: [X, null]` for optional fields.
Function-calling APIs accept only a subset of JSON schema, so we inline references, drop
titles and express optional fields as plain non-required properties.
"""

from typing import Any

from pydantic import BaseModel

DEFS_KEY = "$defs"
REF_KEY = "$ref"
PROPERTIES_KEY = "properties"
DROPPED_KEYS = frozenset({"title", DEFS_KEY})


def tool_parameters(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()
    return _simplify(schema, schema.get(DEFS_KEY, {}))


def _simplify(node: Any, defs: dict[str, Any]) -> Any:
    if isinstance(node, list):
        return [_simplify(item, defs) for item in node]
    if not isinstance(node, dict):
        return node
    if REF_KEY in node:
        return _simplify(defs[node[REF_KEY].rsplit("/", 1)[-1]], defs)
    if "anyOf" in node:
        node = _without_null_option(node)
    return {
        key: _simplify_properties(value, defs) if key == PROPERTIES_KEY else _simplify(value, defs)
        for key, value in node.items()
        if key not in DROPPED_KEYS
    }


def _simplify_properties(properties: dict[str, Any], defs: dict[str, Any]) -> dict[str, Any]:
    """Property names are field names, not schema keywords: a field called `title` stays."""
    return {name: _simplify(schema, defs) for name, schema in properties.items()}


def _without_null_option(node: dict[str, Any]) -> dict[str, Any]:
    options = [option for option in node["anyOf"] if option.get("type") != "null"]
    if len(options) != 1:
        return node
    rest = {key: value for key, value in node.items() if key != "anyOf"}
    return {**options[0], **rest}
