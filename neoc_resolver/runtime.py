"""``require`` at run time: Lua's searchers, with the dependency tree as one more searcher in front of them.

Lua finds a module by trying templates: each ``;``-separated entry of ``package.path`` (Lua files) and then of
``package.cpath`` (C libraries), with ``?`` replaced by the module name, dots turned into directory separators. A C
library's entry point is ``luaopen_`` plus the name with dots as underscores; everything up to and including a
hyphen is dropped first, so ``require("v2-json")`` opens ``v2-json.so`` and calls ``luaopen_json``. When neither
finds ``a.b.c``, the all-in-one searcher looks for a library named ``a`` and calls ``luaopen_a_b_c`` in it.

neoc keeps all of that and adds the tree. In order, ``require(name)`` from some code tries:

1. built-in modules (``std:``, ``lib:``, ``vnd:``), as today;
2. **the dependency searcher**: the modules the calling code depends on. Each one is a folder, searched exactly like
   a template whose ``?`` is the part of the name after the module's own name: ``simd_json`` is
   ``<folder>/neoc-simd_json.so``; ``http_client`` is ``<folder>/init.luau`` and ``http_client.util`` is
   ``<folder>/util.luau`` or ``<folder>/util/init.luau``. Which folder depends on who is asking: a module's own
   dependencies come first, so two modules can depend on different major versions of a third. Anything else in the
   tree can be required too; if two versions of it are installed and the caller did not declare which, that is an
   error naming the fix. A module owns its name: once the tree has ``http_client``, ``http_client.x`` is looked up
   in that module and nowhere else;
3. ``package.path`` (``LUA_PATH``), then ``package.cpath`` (``LUA_CPATH``), then the all-in-one searcher, as in Lua.

Without a project (no neoc.toml) or a shipped app's map there is no tree, and step 2 does nothing: plain Lua.

Loaded modules are cached per file (and entry point), not per name, because two versions of ``simd_json`` can both be
loaded; ``package.loaded[name]`` shows what the project's own code gets for that name.

Native code needs permission. A module from the tree is allowed when it is granted for *its source*: by neoc.toml's
``allow`` together with the source neoc.lock recorded when it was granted, or by ``--allow`` for this run. A library
found on ``cpath`` is allowed by name, as today. Luau code needs no permission.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .errors import PermissionDenied, RequireError
from .solver import ROOT

BUILTIN_PREFIXES = ("std:", "lib:", "vnd:")
DEFAULT_PATH = "./?.luau;./?/init.luau"
DEFAULT_CPATH = ""


@dataclass
class TreeModule:
    key: str
    name: str
    version: str
    source: str
    kind: str
    root: Path
    library: Path | None
    luau_files: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        return f"{self.name} {self.version}"


@dataclass
class Tree:
    modules: dict[str, TreeModule]
    edges: dict[str, dict[str, str]]           # caller key (or ROOT) -> name -> module key
    allow: list[str] = field(default_factory=list)
    grants: dict[str, str] = field(default_factory=dict)


@dataclass
class Loaded:
    via: str            # "builtin" | "dependency" | "package.path" | "package.cpath" | "all-in-one"
    name: str
    file: str | None = None
    symbol: str | None = None
    module: TreeModule | None = None

    def describe(self) -> str:
        if self.via == "builtin":
            return f"{self.name}: built in"
        what = f"{self.name}: {self.file}"
        if self.symbol:
            what += f" ({self.symbol})"
        if self.module is not None:
            what += f" from {self.module.label}, {self.module.source}"
        else:
            what += f" via {self.via}"
        return what


@dataclass
class Env:
    tree: Tree | None
    cwd: Path
    path: str = DEFAULT_PATH
    cpath: str = DEFAULT_CPATH
    cli_allow: set[str] = field(default_factory=set)
    loose_allow: list[str] = field(default_factory=list)   # allow from neoc.toml when there is no lockfile grant to check


def search_paths(variable: str | None, default: str) -> str:
    """Lua's rule: the variable replaces the default, and ``;;`` in it stands for the default."""
    if variable is None:
        return default
    if ";;" in variable:
        return variable.replace(";;", f";{default};").strip(";")
    return variable


def luaopen_symbol(name: str) -> str:
    """``luaopen_`` + the name without anything up to its first hyphen, dots as underscores (neoc and Lua 5.1/5.2)."""
    name = name.split("-", 1)[1] if "-" in name else name
    return "luaopen_" + name.replace(".", "_")


def searchpath(name: str, templates: str, cwd: Path) -> tuple[Path | None, list[str]]:
    """``package.searchpath``: the first template that names an existing file, and every file tried."""
    tried = []
    filename = name.replace(".", "/")
    for template in templates.split(";"):
        if not template:
            continue
        candidate = template.replace("?", filename)
        path = (cwd / candidate) if not os.path.isabs(candidate) else Path(candidate)
        if path.is_file():
            return path, tried
        tried.append(candidate)
    return None, tried


def check_name(name: str) -> None:
    if not isinstance(name, str) or name == "":
        raise RequireError("require needs a module name")
    if any(c in name for c in "/\\") or any(c.isspace() for c in name):
        raise RequireError(f"require({name!r}): a module name has no slashes or spaces", fix="use dots for folders: require(\"format.slug\")")
    if name.startswith(".") or name.endswith(".") or ".." in name:
        raise RequireError(f"require({name!r}): a module name cannot start or end with a dot, or have two in a row")
    if ":" in name and not name.startswith(BUILTIN_PREFIXES):
        raise RequireError(f"require({name!r}): unknown namespace {name.split(':', 1)[0] + ':'!r}", fix="built-in modules are std:, lib: and vnd:")


def require(env: Env, caller: str, name: str) -> Loaded:
    check_name(name)
    if name.startswith(BUILTIN_PREFIXES):
        return Loaded("builtin", name)

    tried: list[str] = []
    if env.tree is not None:
        found = _dependency_searcher(env, caller, name, tried)
        if found is not None:
            return found

    lua_file, lua_tried = searchpath(name, env.path, env.cwd)
    tried += [f"no file '{t}'" for t in lua_tried]
    if lua_file is not None:
        return Loaded("package.path", name, str(lua_file))

    c_file, c_tried = searchpath(name, env.cpath, env.cwd)
    tried += [f"no file '{t}'" for t in c_tried]
    if c_file is not None:
        _check_loose_permission(env, name)
        return Loaded("package.cpath", name, str(c_file), luaopen_symbol(name))

    if "." in name:
        root = name.split(".", 1)[0]
        aio_file, aio_tried = searchpath(root, env.cpath, env.cwd)
        tried += [f"no file '{t}'" for t in aio_tried]
        if aio_file is not None:
            _check_loose_permission(env, root)
            return Loaded("all-in-one", name, str(aio_file), luaopen_symbol(name))

    detail = "\n".join(f"  {t}" for t in tried)
    fix = None
    if env.tree is None:
        fix = "add it to the project (neoc add <source>), or put its file on package.path / package.cpath"
    raise RequireError(f"module '{name}' not found:\n{detail}" if detail else f"module '{name}' not found", fix=fix)


def _dependency_searcher(env: Env, caller: str, name: str, tried: list[str]) -> Loaded | None:
    tree = env.tree
    assert tree is not None
    first, _, rest = name.partition(".")
    if "-" in first:
        return None  # a hyphenated name is never a module's own name: it is for package.cpath's version convention
    declared = tree.edges.get(caller, {})
    key = declared.get(first)
    if key is None and caller in tree.modules and tree.modules[caller].name == first:
        key = caller  # a module's own submodules are its own, whatever else is installed
    if key is None:
        matches = sorted({m.key for m in tree.modules.values() if m.name == first})
        if not matches:
            tried.append(f"no module '{first}' in the dependency tree")
            return None
        if len(matches) > 1:
            versions = ", ".join(tree.modules[k].label for k in matches)
            who = "your project does" if caller == ROOT else f"{tree.modules[caller].label} does"
            fix = (
                f"add it to neoc.toml to choose one: neoc add {tree.modules[matches[-1]].source}"
                if caller == ROOT
                else f"{tree.modules[caller].name} should declare {first} as a dependency"
            )
            raise RequireError(f"more than one version of {first} is installed ({versions}) and {who} not declare which it needs", fix=fix)
        key = matches[0]
    module = tree.modules[key]
    if module.kind == "native":
        _check_tree_permission(env, module)
        assert module.library is not None
        return Loaded("dependency", name, str(module.library), luaopen_symbol(name), module)
    candidates = ["init.luau"] if not rest else [rest.replace(".", "/") + ".luau", rest.replace(".", "/") + "/init.luau"]
    for candidate in candidates:
        path = module.root / candidate
        if path.is_file():
            return Loaded("dependency", name, str(path), None, module)
    raise RequireError(
        f"{module.label} has no module {name} (looked for {', '.join(candidates)} in it)",
        fix=f"check the name; {module.name}'s own modules are {', '.join(_luau_names(module)) or 'none'}",
    )


def _luau_names(module: TreeModule) -> list[str]:
    names = []
    for file in module.luau_files:
        stem = file[: -len(".luau")] if file.endswith(".luau") else file
        if stem == "init":
            names.append(module.name)
        else:
            stem = stem[: -len("/init")] if stem.endswith("/init") else stem
            names.append(module.name + "." + stem.replace("/", "."))
    return sorted(names)


def _check_tree_permission(env: Env, module: TreeModule) -> None:
    tree = env.tree
    assert tree is not None
    if module.name in env.cli_allow:
        return
    granted = tree.grants.get(module.name)
    if module.name in tree.allow and granted == module.source:
        return
    if module.name in tree.allow and granted is not None:
        raise PermissionDenied(
            f"{module.name} is allowed from {granted}, but this {module.name} comes from {module.source}",
            fix=f"confirm the new source with `neoc add {module.source}`, or allow it for one run with --allow {module.name}",
        )
    if module.name in tree.allow:
        raise PermissionDenied(
            f"{module.name} ({module.source}) is native code, and neoc.lock does not say which source its permission is for",
            fix=f"confirm it with `neoc add {module.source}`, or allow it for one run with --allow {module.name}",
        )
    raise PermissionDenied(
        f"{module.name} ({module.source}) is native code and is not allowed",
        fix=f"allow it with `neoc add {module.source}`, or for one run with --allow {module.name}",
    )


def _check_loose_permission(env: Env, name: str) -> None:
    if name in env.cli_allow:
        return
    tree = env.tree
    bare = set(env.loose_allow) if tree is None else set(tree.allow)
    if name in bare:
        return
    raise PermissionDenied(f"{name} is a native library on package.cpath and is not allowed", fix=f"--allow {name}, or add it to allow in neoc.toml")
