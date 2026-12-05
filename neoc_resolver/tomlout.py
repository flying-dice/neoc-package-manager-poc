"""A small TOML writer for the files neoc generates whole (neoc.lock, a folder's sidecar files, a shipped app's map).

neoc.toml is never rewritten whole: ``manifest.py`` edits it in place so the user's comments and order survive
(the Rust port uses ``toml_edit`` for that).
"""

from __future__ import annotations

import json
import re

_BARE_KEY = re.compile(r"^[A-Za-z0-9_-]+$")


def key(k: str) -> str:
    return k if _BARE_KEY.match(k) else json.dumps(k)


def value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)  # a JSON string is a valid TOML basic string
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(value(x) for x in v) + "]"
    assert isinstance(v, dict), type(v)
    return "{ " + ", ".join(f"{key(k)} = {value(x)}" for k, x in v.items()) + " }" if v else "{}"


def table(name: str, items: dict) -> str:
    lines = [f"[{name}]"] if name else []
    lines += [f"{key(k)} = {value(v)}" for k, v in items.items()]
    return "\n".join(lines)


def array_table(name: str, items: dict) -> str:
    lines = [f"[[{name}]]"]
    lines += [f"{key(k)} = {value(v)}" for k, v in items.items()]
    return "\n".join(lines)
