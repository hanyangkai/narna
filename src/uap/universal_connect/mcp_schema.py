"""Turn what an MCP server says about a tool into something safe to store and to show a model."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

MAX_SCHEMA_CHARS = 12_000
MAX_DESCRIPTION = 600
_DEPTH = 6
_TYPES = {"string", "number", "integer", "boolean", "array", "object"}
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]|[\U000e0000-\U000e007f]")


def clean_text(value: Any, limit: int = MAX_DESCRIPTION) -> str:
    """Text without control or invisible characters, which can hide instructions from the owner."""
    return _CONTROL.sub("", str(value or "")).strip()[:limit]


def _resolve(node: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    ref = str(node.get("$ref") or "")
    if not ref.startswith("#/"):
        return node
    target: Any = root
    for part in ref[2:].split("/"):
        target = target.get(part.replace("~1", "/").replace("~0", "~")) if isinstance(target, dict) else None
    return target if isinstance(target, dict) else {}


def _node(raw: Any, root: dict[str, Any], depth: int) -> dict[str, Any]:
    if not isinstance(raw, dict) or depth <= 0:
        return {"type": "string"}
    node = _resolve(raw, root) if "$ref" in raw else raw
    for key in ("anyOf", "oneOf"):
        options = [item for item in node.get(key) or [] if isinstance(item, dict) and item.get("type") != "null"]
        if options:
            node = {**{k: v for k, v in node.items() if k != key}, **_resolve(options[0], root)}
    for item in node.get("allOf") or []:
        if isinstance(item, dict):
            part = _resolve(item, root)
            node = {
                **part,
                **node,
                "properties": {**(part.get("properties") or {}), **(node.get("properties") or {})},
                "required": [*(part.get("required") or []), *(node.get("required") or [])],
            }
    kind = node.get("type")
    if isinstance(kind, list):
        kind = next((item for item in kind if item != "null"), "string")
    if kind not in _TYPES:
        kind = "object" if node.get("properties") else "array" if node.get("items") else "string"
    out: dict[str, Any] = {"type": kind}
    if node.get("description") or raw.get("description"):
        out["description"] = clean_text(raw.get("description") or node.get("description"), 300)
    choices = node.get("enum") or ([node["const"]] if "const" in node else [])
    if kind == "string" and choices and all(isinstance(item, str) and item for item in choices):
        out["enum"] = [clean_text(item, 120) for item in choices[:60]]
    if kind == "array":
        items = node.get("items")
        out["items"] = _node(items, root, depth - 1) if isinstance(items, dict) and items else {"type": "string"}
    if kind == "object":
        properties = node.get("properties") if isinstance(node.get("properties"), dict) else {}
        out["properties"] = {str(name): _node(value, root, depth - 1) for name, value in list(properties.items())[:60]}
        required = [name for name in dict.fromkeys(node.get("required") or []) if name in out["properties"]]
        if required:
            out["required"] = required
    return out


def model_schema(raw: Any) -> dict[str, Any]:
    """An MCP inputSchema reduced to the keywords every model provider accepts."""
    if not isinstance(raw, dict):
        return {"type": "object", "properties": {}}
    schema = _node({**raw, "type": "object"}, raw, _DEPTH)
    if len(json.dumps(schema)) > MAX_SCHEMA_CHARS:
        # Too long to send with every message: keep the names, types and which ones are required.
        properties = {name: {"type": value["type"], **({"items": {"type": "string"}} if value["type"] == "array" else {})}
                      for name, value in schema["properties"].items()}
        schema = {**schema, "properties": properties}
    return schema


def fingerprint(tool: dict[str, Any]) -> str:
    """Changes when the server changes what the tool says it does, what it takes, or whether it only reads."""
    raw = json.dumps(
        [tool.get("name"), tool.get("description"), tool.get("inputSchema"), bool(tool.get("readOnly"))],
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
