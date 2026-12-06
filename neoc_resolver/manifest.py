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

from dataclasses import dataclass, field
from pathlib import Path

import tomlkit
from tomlkit.items import Table

from . import specifier as specs
from .errors import SpecifierError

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
    try:
        text = path.read_text()
        data = tomllib.loads(text)
    except UnicodeDecodeError:
        raise SpecifierError(f"{path} is not valid TOML: it is not UTF-8 text") from None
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
#
# Edits go through tomlkit, which keeps the file's comments, order and spelling (as toml_edit does in the Rust port).
# Every edit is parsed again before it is kept, and must say exactly what was meant.


def _document(manifest: Manifest) -> tomlkit.TOMLDocument:
    return tomlkit.parse(manifest.text)


def _keep(manifest: Manifest, document: tomlkit.TOMLDocument, dependencies: dict[str, str], allow: list[str]) -> None:
    text = tomlkit.dumps(document).lstrip("\n")
    data = tomllib.loads(text)
    assert data.get("dependencies", {}) == dependencies and data.get("allow", []) == allow, text
    manifest.text = text
    manifest.dependencies = dict(dependencies)
    manifest.allow = list(allow)


def set_dependency(manifest: Manifest, name: str, source: str) -> None:
    document = _document(manifest)
    table = document.get("dependencies")
    if table is None:
        table = tomlkit.table()
        document.add("dependencies", table)
    elif not isinstance(table, Table):
        raise SpecifierError(f"{manifest.path}: neoc can only edit dependencies written as a [dependencies] table")
    table[name] = source
    _keep(manifest, document, {**manifest.dependencies, name: source}, manifest.allow)


def remove_dependency(manifest: Manifest, name: str) -> None:
    document = _document(manifest)
    table = document["dependencies"]
    del table[name]
    if not table:
        del document["dependencies"]  # an empty [dependencies] table goes with its last entry
    _keep(manifest, document, {k: v for k, v in manifest.dependencies.items() if k != name}, manifest.allow)


def set_allow(manifest: Manifest, names: list[str]) -> None:
    document = _document(manifest)
    if not names:
        document.remove("allow")  # no permissions left: the key goes too
    elif "allow" in document:
        document["allow"] = names
    else:
        _insert_before_tables(document, "allow", names)
    _keep(manifest, document, manifest.dependencies, names)


def _insert_before_tables(document: tomlkit.TOMLDocument, key: str, item: object) -> None:
    """Put a top-level key after the other top-level keys, before the first table, as a person would write it."""
    keys = [k for k, v in document.items() if not isinstance(v, Table)]
    if keys:
        document.add(key, item)
        return
    tables = list(document.items())
    for k, _ in tables:
        document.remove(k)
    document.add(key, item)
    for k, v in tables:
        document.add(tomlkit.nl())
        document.add(k, v)
