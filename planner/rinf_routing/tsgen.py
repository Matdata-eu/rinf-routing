"""Generate web/src/api/types.ts from the planner's OpenAPI schemas (ADR 0008).

`python -m rinf_routing.tsgen > ../web/src/api/types.ts`. CI regenerates it and fails when the
committed file differs. Small on purpose: it covers what models.py uses (objects, enums, arrays,
unions, nullables, maps, literals). Extend it when a model needs more.
"""

from __future__ import annotations

import sys

from .main import app


def _ts(s: dict) -> str:
    if "$ref" in s:
        return s["$ref"].rsplit("/", 1)[-1]
    if "const" in s:
        return repr(s["const"]).replace("'", '"') if isinstance(s["const"], str) else str(s["const"]).lower()
    if "enum" in s:
        return " | ".join(f'"{v}"' for v in s["enum"])
    for key in ("anyOf", "oneOf"):
        if key in s:
            return " | ".join(dict.fromkeys(_ts(x) for x in s[key]))
    t = s.get("type")
    if t == "array":
        inner = _ts(s.get("items", {}))
        return f"({inner})[]" if "|" in inner else f"{inner}[]"
    if t == "object":
        if s.get("properties"):
            return _obj(s)
        add = s.get("additionalProperties")
        return f"Record<string, {_ts(add) if isinstance(add, dict) else 'unknown'}>"
    return {"string": "string", "integer": "number", "number": "number", "boolean": "boolean", "null": "null"}.get(
        t, "unknown"
    )


def _obj(s: dict, indent: str = "  ") -> str:
    req = set(s.get("required", []))
    lines = ["{"]
    for name, prop in s["properties"].items():
        if desc := prop.get("description"):
            lines.append(f"{indent}/** {desc} */")
        opt = "" if name in req else "?"
        lines.append(f"{indent}{name}{opt}: {_ts(prop)};")
    lines.append("}")
    return "\n".join(lines)


def generate() -> str:
    schemas = app.openapi()["components"]["schemas"]
    out = [
        "// Generated from the planner's pydantic models (planner/rinf_routing/models.py).",
        "// Do not edit: run `npm run gen:api` in web/ (ADR 0008).",
        "",
    ]
    for name in sorted(schemas):
        s = schemas[name]
        if desc := s.get("description"):
            out.append("/** " + " ".join(desc.split()) + " */")
        if s.get("type") == "object" and "properties" in s:
            out.append(f"export interface {name} {_obj(s)}")
        else:
            out.append(f"export type {name} = {_ts(s)};")
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.write(generate())
