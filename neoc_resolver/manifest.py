"""neoc.toml: what the user asked for. Read strictly, edited in place.

    main  = "src/main.luau"
    allow = ["simd_json", "std:io"]

    [dependencies]
    simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1.3"

    [mirrors]
    "github:flying-dice" = "https://cdn.example.com/neoc/flying-dice/"

A dependency is always a string holding a full source. Its key is the module's name: the name the module exports
and the name your code requires. Keys neoc does not know are kept as they are.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import specifier as specs
from .errors import SpecifierError
from .tomlout import value

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]

FILE = "neoc.toml"


@dataclass
class Manifest:
    path: Path
    text: str
    dependencies: dict[str, str] = field(default_factory=dict)
    allow: list[str] = field(default_factory=list)
    mirrors: dict[str, str] = field(default_factory=dict)

    @property
    def directory(self) -> str:
        return str(self.path.parent)

    def save(self) -> None:
        self.path.write_text(self.text)


def find(start: Path) -> Path | None:
    """The neoc.toml governing ``start``: in it or the nearest folder above."""
    for folder in [start, *start.parents]:
        candidate = folder / FILE
        if candidate.is_file():
            return candidate
    return None


def load(path: Path) -> Manifest:
    text = path.read_text()
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise SpecifierError(f"{path} is not valid TOML: {error}") from None
    deps = data.get("dependencies", {})
    if not isinstance(deps, dict):
        raise SpecifierError(f"{path}: dependencies must be a table, [dependencies]")
    for name, source in deps.items():
        if isinstance(source, dict):
            raise SpecifierError(
                f"{path}: dependency {name} is a table; a dependency is one string holding its full source",
                fix=f'{name} = "github:owner/repo#^1.2"',
            )
        if not isinstance(source, str):
            raise SpecifierError(f"{path}: dependency {name} must be a string such as \"github:owner/repo\"")
        if not specs.is_identifier(name):
            raise SpecifierError(
                f"{path}: {name!r} cannot be a dependency's name: it must be the module's name, a Lua identifier",
                fix="use the name the module's code is required by, such as simd_json",
            )
        try:
            specs.parse(source)
        except SpecifierError as error:
            raise SpecifierError(f"{path}: dependency {name}: {error.message}", fix=error.fix) from None
    allow = data.get("allow", [])
    if not isinstance(allow, list) or not all(isinstance(a, str) for a in allow):
        raise SpecifierError(f"{path}: allow must be a list of module names")
    mirrors = data.get("mirrors", {})
    if not isinstance(mirrors, dict):
        raise SpecifierError(f"{path}: mirrors must be a table")
    return Manifest(path, text, dict(deps), list(allow), dict(mirrors))


# --- editing in place ---------------------------------------------------------------------------------------------

_HEADER = re.compile(r"^\s*\[")


def _section(lines: list[str], name: str) -> tuple[int, int] | None:
    header = re.compile(rf"^\s*\[\s*{re.escape(name)}\s*\]\s*(#.*)?$")
    start = next((i for i, line in enumerate(lines) if header.match(line)), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if _HEADER.match(lines[i])), len(lines))
    return start, end


def _trim(lines: list[str]) -> None:
    while lines and not lines[-1].strip():
        lines.pop()


def set_dependency(manifest: Manifest, name: str, source: str) -> None:
    lines = manifest.text.splitlines()
    entry = f"{name} = {value(source)}"
    found = _section(lines, "dependencies")
    if found is None:
        if re.search(r"^\s*dependencies\s*=", manifest.text, re.M):
            raise SpecifierError(f"{manifest.path}: neoc can only edit dependencies written as a [dependencies] table")
        _trim(lines)
        lines += ([""] if lines else []) + ["[dependencies]", entry]
    else:
        start, end = found
        key = re.compile(rf"^\s*{re.escape(name)}\s*=")
        at = next((i for i in range(start + 1, end) if key.match(lines[i])), None)
        if at is not None:
            lines[at] = entry
        else:
            last = max((i for i in range(start, end) if lines[i].strip()), default=start)
            lines.insert(last + 1, entry)
    manifest.text = "\n".join(lines) + "\n"
    manifest.dependencies[name] = source


def remove_dependency(manifest: Manifest, name: str) -> None:
    lines = manifest.text.splitlines()
    found = _section(lines, "dependencies")
    if found:
        start, end = found
        key = re.compile(rf"^\s*{re.escape(name)}\s*=")
        lines = [line for i, line in enumerate(lines) if not (start < i < end and key.match(line))]
        found = _section(lines, "dependencies")
        if found and not any(lines[i].strip() for i in range(found[0] + 1, found[1])):
            del lines[found[0] : found[1]]  # an empty [dependencies] table goes with its last entry
            _trim(lines)
    manifest.text = "\n".join(lines) + "\n" if lines else ""
    manifest.dependencies.pop(name, None)


def set_allow(manifest: Manifest, names: list[str]) -> None:
    lines = manifest.text.splitlines()
    first_header = next((i for i, line in enumerate(lines) if _HEADER.match(line)), len(lines))
    start = next((i for i in range(first_header) if re.match(r"^\s*allow\s*=", lines[i])), None)
    entry = f"allow = {value(names)}"
    if start is not None:
        end = start
        depth = lines[start].count("[") - lines[start].count("]")
        while depth > 0 and end + 1 < len(lines):
            end += 1
            depth += lines[end].count("[") - lines[end].count("]")
        lines[start : end + 1] = [entry]
    else:
        insert = first_header
        while insert > 0 and not lines[insert - 1].strip():
            insert -= 1
        lines.insert(insert, entry)
        if insert < len(lines) - 1 and lines[insert + 1].strip():
            lines.insert(insert + 1, "")
    manifest.text = "\n".join(lines) + "\n"
    manifest.allow = list(names)
