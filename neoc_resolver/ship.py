"""Leaving the project behind: a shipped app carries its resolved tree, so it runs without neoc.toml.

- ``neoc compile --target T`` freezes the tree and the files for one platform into the app. It runs offline.
- ``neoc bundle`` freezes the tree with every platform's download address and checksum; the machine it lands on
  fetches its own platform's files (checked against those checksums). ``--vendor`` puts every platform's files in
  as well, so it runs offline anywhere.

Either way the app holds ``neoc.lock`` (the frozen tree) and ``neoc-app.toml`` (what kind of app it is and the
permissions it asks for), and ``require`` inside it searches exactly as it did in the project. A ``file:`` module is
always copied in as it is at that moment, because its path means nothing on another machine.
"""

from __future__ import annotations

import dataclasses
import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from . import lock as lockfile
from . import safepath
from . import manifest as manifests
from .errors import ShipError
from .index import Host, library_ext
from .network import local_module
from .project import Context, _require_manifest, sync
from .runtime import Tree, TreeModule
from .store import Store
from .tomlout import table

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]

APP_FILE = "neoc-app.toml"
_APP_ENTRIES = {APP_FILE, "neoc.lock", "lib"}  # everything neoc puts in an app


def _copy_build(ctx: Context, manifest, package: lockfile.LockedPackage, build: lockfile.LockedBuild, target: str, out: Path) -> str:
    """Copy one build into the app under lib/<sha256>/ and return that folder, relative to the app."""
    store = Store(ctx.home)
    installed = store.install(package, build, ctx.network(manifest), target, [])
    folder = out / "lib" / build.sha256
    folder.mkdir(parents=True, exist_ok=True)  # modules with identical contents share it; each adds its own files
    if package.kind == "native":
        assert installed.library is not None
        shutil.copyfile(installed.library, folder / f"neoc-{package.name}.{library_ext(target)}")
    else:
        for file in package.luau_entries:
            destination = safepath.inside(folder, file)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(installed.root / file, destination)
    return f"lib/{build.sha256}"


def _live(ctx: Context, p: lockfile.LockedPackage) -> lockfile.LockedPackage:
    """A local module as it is on disk now: its files and checksums, which may have changed since neoc.lock was
    written, because a local module is live. Anything else is shipped as locked."""
    if not p.is_local:
        return p
    module = local_module(p.path, p.name, ctx.host)
    builds = [lockfile.LockedBuild(b.target, b.abi, b.file, b.sha256, b.file) for b in module.builds]
    return dataclasses.replace(p, luau_files=list(module.luau_files), builds=builds)


def _staging(out: Path, out_arg: str) -> Path:
    """A new, empty folder beside ``out`` to build the app in. ``out`` must be absent, empty, or an app neoc made."""
    if out.is_symlink():
        raise ShipError(f"{out_arg} is a link; neoc does not ship an app through a link", fix="choose another --out")
    is_app = (out / APP_FILE).is_file() and {p.name for p in out.iterdir()} <= _APP_ENTRIES
    if (out.exists() and not out.is_dir()) or (out.is_dir() and any(out.iterdir()) and not is_app):
        raise ShipError(f"{out_arg} is not empty and is not a neoc app", fix="choose another --out, or empty it first")
    out.parent.mkdir(parents=True, exist_ok=True)
    return safepath.ordinary(Path(tempfile.mkdtemp(dir=out.parent, prefix=f".{out.name}.building-")))


def _publish(staging: Path, out: Path) -> None:
    """Put the finished app in place of ``out``; the app that was there is removed only once the new one is in place."""
    if out.exists():
        holder = Path(tempfile.mkdtemp(dir=out.parent, prefix=f".{out.name}.old-"))
        os.rename(out, holder / out.name)
        try:
            os.rename(staging, out)
        finally:  # if the new app could not be put in place, the old one goes back
            if not out.exists(): os.rename(holder / out.name, out)  # noqa: E701
            shutil.rmtree(holder, ignore_errors=True)
    else:
        os.rename(staging, out)


@contextmanager
def _building(out: Path, out_arg: str) -> Iterator[Path]:
    staging = _staging(out, out_arg)
    try:
        yield staging
        _publish(staging, out)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def compile_app(ctx: Context, target: str, out_arg: str) -> None:
    manifest = _require_manifest(ctx)
    lock = sync(ctx, manifest)
    out = (ctx.cwd / out_arg)
    missing = []
    for p in lock.packages.values():
        if p.build_for_target(target) is None:
            missing.append(f"  {p.label} ({p.source}) has builds for: {', '.join(sorted(b.target for b in p.builds)) or 'none'}")
    if missing:
        raise ShipError(f"cannot compile for {target}:\n" + "\n".join(missing), fix=f"choose a target every module is built for, or ask their authors to build for {target}")
    with _building(out, out_arg) as staging:
        frozen = lockfile.Lock(lock.neoc, lock.abi, lock.dependencies, lock.resolved, {}, dict(lock.grants))
        for key, p in lock.packages.items():
            p = _live(ctx, p)
            build = p.build_for_target(target)
            assert build is not None
            if p.is_local:
                ctx.say(f"note: {p.name} is copied in from {p.path} as it is now")
            where = _copy_build(ctx, manifest, p, build, target, staging)
            frozen.packages[key] = lockfile.LockedPackage(
                p.key, p.name, p.version, p.source, p.kind, p.tag, p.commit, p.index_sha256, where, p.luau_files, p.dependencies,
                [lockfile.LockedBuild(build.target, build.abi, build.file, build.sha256, "")],
            )
        lockfile.write(staging, frozen)
        (staging / APP_FILE).write_text(table("", {"kind": "compiled", "target": target, "allow": manifest.allow}) + "\n")
    ctx.say(f"Compiled for {target} into {out_arg} ({len(lock.packages)} module(s) inside)")


def bundle_app(ctx: Context, out_arg: str, vendor: bool) -> None:
    manifest = _require_manifest(ctx)
    lock = sync(ctx, manifest)
    out = (ctx.cwd / out_arg)
    with _building(out, out_arg) as staging:
        frozen = lockfile.Lock(lock.neoc, lock.abi, lock.dependencies, lock.resolved, {}, dict(lock.grants))
        for key, p in lock.packages.items():
            p = _live(ctx, p)
            path = ""
            if p.is_local or vendor:
                for build in p.builds:
                    path = _copy_build(ctx, manifest, p, build, build.target if build.target != "any" else ctx.host.target, staging)
                if p.is_local:
                    ctx.say(f"note: {p.name} is copied in from {p.path} as it is now")
            frozen.packages[key] = lockfile.LockedPackage(
                p.key, p.name, p.version, p.source, p.kind, p.tag, p.commit, p.index_sha256, path if p.is_local else "",
                p.luau_files, p.dependencies, list(p.builds),
            )
        lockfile.write(staging, frozen)
        (staging / APP_FILE).write_text(table("", {"kind": "bundle", "vendored": vendor, "allow": manifest.allow}) + "\n")
    ctx.say(f"Bundled into {out_arg}" + (" with every platform's files" if vendor else "; each machine fetches its own platform's files"))


def _app_info(path: Path, app_arg: str) -> dict:
    """A shipped app's neoc-app.toml, refused with a reason when it is not what neoc wrote."""
    try:
        info = tomllib.loads(path.read_text()) if path.is_file() else {"kind": None}  # never a device's endless bytes
    except (tomllib.TOMLDecodeError, *safepath.UNREADABLE):
        info = {"kind": None}
    allow = info.get("allow", [])
    checks = [
        (not (isinstance(allow, list) and all(isinstance(a, str) for a in allow)), "its allow is not a list of module names"),
        (info.get("kind") not in ("compiled", "bundle"), "it does not say whether the app is compiled or a bundle"),
        (info.get("kind") == "compiled" and not isinstance(info.get("target"), str), "it does not say which platform it was compiled for"),
    ]
    problem = next((message for failed, message in checks if failed), None)
    if problem:
        raise ShipError(f"{app_arg}/{APP_FILE} is damaged: {problem}", fix="compile or bundle the app again")
    return info


def app_tree(ctx: Context, app_arg: str) -> Tree:
    """The tree of a shipped app, ready for ``require``: no neoc.toml involved."""
    app = (ctx.cwd / app_arg)
    info_path = app / APP_FILE
    if not info_path.is_file():
        raise ShipError(f"{app_arg} is not a compiled or bundled neoc app (it has no {APP_FILE})")
    info = _app_info(info_path, app_arg)
    lock = lockfile.read(app)
    if lock is None:
        raise ShipError(f"{app_arg} has no neoc.lock, so it is not a whole neoc app", fix="compile or bundle it again")
    host = ctx.host
    if info["kind"] == "compiled" and info["target"] != host.target:
        raise ShipError(f"{app_arg} was compiled for {info['target']}, and this machine is {host.target}", fix=f"compile it with --target {host.target}")
    modules: dict[str, TreeModule] = {}
    network = ctx.network(None)
    store = Store(ctx.home)
    for key, p in lock.packages.items():
        build = p.build_for(host)
        if build is None and p.build_for_target(host.target) is not None:
            raise ShipError(
                f"{app_arg}'s {p.label} was built for another neoc (its module ABI differs from this neoc's)",
                fix=f"compile or bundle it again with neoc {host.neoc}",
            )
        if build is None:
            raise ShipError(f"{app_arg} has no {host.target} build of {p.label}", fix="bundle it on a machine where every module has a build for this platform")
        vendored = app / "lib" / build.sha256
        if vendored.is_dir():  # compiled, vendored, or a local module (always copied in)
            root = vendored
        else:
            root = store.install(p, build, network, host.target, []).root
        library = root / f"neoc-{p.name}.{library_ext(host.target)}" if p.kind == "native" else None
        modules[key] = TreeModule(key, p.name, p.version, p.source, p.kind, root, library, p.luau_entries)
    return Tree(modules, lock.edges(), list(info.get("allow", [])), dict(lock.grants))


__all__ = ["compile_app", "bundle_app", "app_tree", "Host", "manifests"]
