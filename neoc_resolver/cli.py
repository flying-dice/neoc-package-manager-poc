"""The reference ``neoc`` commands for modules. Same words, same output and same refusals the real CLI will have.

``neoc require NAME`` stands in for a script calling ``require(NAME)`` (the reference has no Luau VM): it prints
which file would be loaded and its entry point, or the error the script would raise.

Test seams, read from the environment: ``NEOC_WORLD`` (what remote sources publish), ``NEOC_HOME`` (store and user
config), ``NEOC_VERSION`` and ``NEOC_TARGET`` (which neoc, on which platform).
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import folder, project, ship
from . import specifier as specs
from .errors import NeocError
from .runtime import DEFAULT_CPATH, DEFAULT_PATH, Env, require, search_paths
from .solver import ROOT


def _ask_stdin(prompt: str) -> str | None:
    sys.stdout.write(specs.scrub(prompt))
    sys.stdout.flush()
    line = sys.stdin.readline()
    if line == "":
        return None  # no terminal and nothing piped: nobody to ask
    sys.stdout.write("\n")
    return line


class _UsageError(Exception):
    """A command line argparse refused, with the usage line it would print."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):  # type: ignore[override]
        # returned through run(), so the message is redacted like any other error, never printed as typed
        raise _UsageError(self.format_usage() + f"{self.prog}: error: {message}")


def _parser() -> argparse.ArgumentParser:
    p = _Parser(prog="neoc", description="neoc's module commands (reference implementation)")
    sub = p.add_subparsers(dest="command", required=True)

    a = sub.add_parser("add", help="add a module to the project, and allow its native code")
    a.add_argument("source")
    a.add_argument("--module", help="which module, when the source has several")
    a.add_argument("--yes", action="store_true", help="allow native code without asking")

    r = sub.add_parser("remove", help="remove a module from the project")
    r.add_argument("name")

    u = sub.add_parser("update", help="move modules to the newest versions their ranges allow")
    u.add_argument("names", nargs="*")
    u.add_argument("--yes", action="store_true")

    i = sub.add_parser("install", help="fetch everything neoc.lock needs (neoc run does this itself)")
    i.add_argument("--locked", action="store_true", help="fail rather than change neoc.lock (CI)")

    ls = sub.add_parser("list", help="the project's modules")
    ls.add_argument("--tree", action="store_true")

    w = sub.add_parser("why", help="why a module is in the project")
    w.add_argument("name")

    q = sub.add_parser("require", help="what require(NAME) loads, as a script would")
    q.add_argument("name")
    q.add_argument("--from", dest="caller", default=None, help="the module whose code calls require (default: the project's own)")
    q.add_argument("--allow", default="", help="comma-separated modules allowed for this run")
    q.add_argument("--app", default=None, help="a compiled or bundled app to run instead of the project")
    q.add_argument("--locked", action="store_true")

    m = sub.add_parser("module", help="modules in a folder, without a project")
    msub = m.add_subparsers(dest="module_command", required=True)
    mi = msub.add_parser("install")
    mi.add_argument("source")
    mi.add_argument("--into", required=True)
    mi.add_argument("--module")
    ml = msub.add_parser("list")
    ml.add_argument("folder")

    n = sub.add_parser("init", help="start a project")
    n.add_argument("--from", dest="from_folder", required=True, help="a folder of modules installed by neoc module install")

    c = sub.add_parser("compile", help="one app for one platform, with everything inside")
    c.add_argument("--target", required=True)
    c.add_argument("--out", required=True)

    b = sub.add_parser("bundle", help="one app for every platform")
    b.add_argument("--out", required=True)
    b.add_argument("--vendor", action="store_true", help="include every platform's files, to run offline")
    return p


def _caller_key(tree, caller: str | None) -> str:
    if caller is None:
        return ROOT
    name, _, version = caller.partition("@")
    keys = sorted(k for k, m in tree.modules.items() if m.name == name and (not version or m.version == version))
    if not keys:
        raise NeocError(f"no module {caller} in the tree")
    if len(keys) > 1:
        raise NeocError(f"{name} is in the tree more than once ({', '.join(tree.modules[k].label for k in keys)})", fix=f"say which: --from {name}@{tree.modules[keys[0]].version}")
    return keys[0]


def run(argv: list[str], cwd: Path, env: dict[str, str], ask=_ask_stdin, echo: bool = False) -> tuple[int, list[str], str]:
    try:
        args = _parser().parse_args(argv)
    except _UsageError as error:
        return 2, [], _redact(str(error), argv)  # which word was a source is unknown here: mask every one
    sources = [args.source] if hasattr(args, "source") else []
    sources += [word for word in argv if specs.looks_like_source(word)]  # one pasted where a name belongs
    ctx = project.make_context(cwd, env, ask)
    ctx.echo = echo
    try:
        if args.command == "add":
            project.add(ctx, args.source, args.module, args.yes)
        elif args.command == "remove":
            project.remove(ctx, args.name)
        elif args.command == "update":
            project.update(ctx, args.names, args.yes)
        elif args.command == "install":
            project.install(ctx, args.locked)
        elif args.command == "list":
            project.list_tree(ctx, args.tree)
        elif args.command == "why":
            project.why(ctx, args.name)
        elif args.command == "require":
            _require(ctx, args)
        elif args.command == "module":
            if args.module_command == "install":
                folder.install_into(ctx, args.source, args.into, args.module)
            else:
                folder.list_folder(ctx, args.folder)
        elif args.command == "init":
            folder.init_from(ctx, args.from_folder)
        elif args.command == "compile":
            ship.compile_app(ctx, args.target, args.out)
        elif args.command == "bundle":
            ship.bundle_app(ctx, args.out, args.vendor)
        return 0, ctx.out, ""
    except NeocError as error:
        return 1, ctx.out, _redact(f"error: {error.message}" + (f"\n  fix: {error.fix}" if error.fix else ""), sources)
    except OSError as error:  # what the system refused that no check above foresaw: a name too long, a full disk
        where = f": {error.filename}" if error.filename else ""
        return 1, ctx.out, _redact(f"error: {error.strerror or error}{where}", sources)


def _redact(text: str, words: list[str]) -> str:
    """``text`` with each of ``words`` masked (see ``specifier.mask``), so a token, password or query string typed
    on the command line never reaches a terminal or a CI log. Only sources are passed once the command is known: a
    module name such as simd_json@0.1.5 is not a secret and prints as typed."""
    for word in words:
        safe = specs.mask(word)
        if safe != word and not specs.carries_no_secret(word):
            text = text.replace(word, safe).replace(repr(word)[1:-1], repr(safe)[1:-1])
    return "\n".join(specs.scrub(line) for line in text.split("\n"))


def _require(ctx: project.Context, args) -> None:
    from . import manifest as manifests

    allow = {a for a in args.allow.split(",") if a}
    path = search_paths(ctx.env.get("LUA_PATH"), DEFAULT_PATH)
    cpath = search_paths(ctx.env.get("LUA_CPATH"), DEFAULT_CPATH)
    tree = None
    loose: list[str] = []
    if args.app:
        tree = ship.app_tree(ctx, args.app)
    else:
        found = manifests.find(ctx.cwd)
        if found is not None:
            manifest = manifests.load(found)
            lock = project.sync(ctx, manifest, args.locked)
            tree = project.tree_for(ctx, manifest, lock) if lock.packages else None
            loose = list(manifest.allow)
            if tree is None:
                loose = list(manifest.allow)
    caller = _caller_key(tree, args.caller) if tree is not None else ROOT
    if tree is None and args.caller:
        raise NeocError(f"there is no dependency tree here, so there is no module {args.caller} to require from")
    loaded = require(Env(tree, ctx.cwd, path, cpath, allow, loose), caller, args.name)
    ctx.say(f"loaded {loaded.describe()}")


def main() -> None:  # pragma: no cover - the console entry point
    code, _, err = run(sys.argv[1:], Path.cwd(), dict(os.environ), echo=True)
    if err:
        print(err, file=sys.stderr)
    sys.exit(code)
