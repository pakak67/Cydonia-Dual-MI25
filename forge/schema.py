"""A JSON Schema subset: enough to hold agents to a machine-readable contract without a dependency."""
from __future__ import annotations

import json
import re

_T = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def validate(v, s: dict, path: str = "$") -> list[str]:
    """Returns the list of problems (empty: valid)."""
    errs: list[str] = []
    if "anyOf" in s:
        alts = [validate(v, a, path) for a in s["anyOf"]]
        return [] if any(not a for a in alts) else [f"{path}: matches none of the allowed forms ({alts[0][0]})"]
    t = s.get("type")
    if t:
        ts = t if isinstance(t, list) else [t]
        ok = False
        for one in ts:
            if one == "number":
                ok |= isinstance(v, (int, float)) and not isinstance(v, bool)
            elif one == "integer":
                ok |= isinstance(v, int) and not isinstance(v, bool)
            else:
                ok |= isinstance(v, _T[one])
        if not ok:
            return [f"{path}: expected {'/'.join(ts)}, got {type(v).__name__}"]
    if "enum" in s and v not in s["enum"]:
        errs.append(f"{path}: {v!r} is not one of {s['enum']}")
    if isinstance(v, str):
        if len(v) < s.get("minLength", 0):
            errs.append(f"{path}: shorter than {s['minLength']} characters")
        if "maxLength" in s and len(v) > s["maxLength"]:
            errs.append(f"{path}: longer than {s['maxLength']} characters ({len(v)})")
        if "pattern" in s and not re.search(s["pattern"], v):
            errs.append(f"{path}: {v[:80]!r} does not match {s['pattern']}")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if "minimum" in s and v < s["minimum"]:
            errs.append(f"{path}: {v} < {s['minimum']}")
        if "maximum" in s and v > s["maximum"]:
            errs.append(f"{path}: {v} > {s['maximum']}")
    if isinstance(v, list):
        if len(v) < s.get("minItems", 0):
            errs.append(f"{path}: {len(v)} items, at least {s['minItems']} needed")
        if "maxItems" in s and len(v) > s["maxItems"]:
            errs.append(f"{path}: {len(v)} items, at most {s['maxItems']} allowed")
        if "items" in s:
            for i, x in enumerate(v):
                errs += validate(x, s["items"], f"{path}[{i}]")
    if isinstance(v, dict):
        for k in s.get("required", []):
            if k not in v:
                errs.append(f"{path}: missing \"{k}\"")
        props = s.get("properties", {})
        for k, x in v.items():
            if k in props:
                errs += validate(x, props[k], f"{path}.{k}")
            elif s.get("additionalProperties") is False:
                errs.append(f"{path}: unknown key \"{k}\"")
            elif isinstance(s.get("additionalProperties"), dict):
                errs += validate(x, s["additionalProperties"], f"{path}.{k}")
    return errs


def extract_json(text: str):
    """The last JSON object or array in a model's reply (fenced or bare); None when there is none."""
    if not text:
        return None
    for m in reversed(list(re.finditer(r"```(?:json)?\s*\n(.*?)```", text, re.S))):
        try:
            return json.loads(m.group(1))
        except ValueError:
            continue
    dec = json.JSONDecoder()
    best = None
    i = 0
    while i < len(text):
        if text[i] in "{[":
            try:
                v, end = dec.raw_decode(text, i)
            except ValueError:
                i += 1
                continue
            if isinstance(v, (dict, list)):
                best = v
            i = end
        else:
            i += 1
    return best
