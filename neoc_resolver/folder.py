"""A folder of modules: the way to use modules without a project, and what a project turns into for a folder-based setup.

    neoc module install github:flying-dice/neoc-vnd-simd-json --into ./mods
    LUA_CPATH="./mods/neoc-?.dylib" LUA_PATH="./mods/?.luau;./mods/?/init.luau" neoc run game.luau --allow simd_json

The folder *is* the state: what is in it is what can be required, through plain ``package.path`` and
``package.cpath``. Each module carries a small ``neoc-<name>.toml`` beside its files (where it came from, its
version and checksum, what it needs), so the folder stays explainable (``neoc module list``), updatable, and can be
turned back into a project (``neoc init --from``).

Its one limit is Lua's: a template maps a name to one file, so a folder holds one version of each module. A tree that
needs two cannot be installed into a folder, and the error says so and why.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from . import lock as lockfile
from . import safepath
from . import specifier as specs
from .errors import FolderError, VersionError
from .index import library_ext
from .network import sha256
from .project import Context
from .semver import Requirement, Version
from .solver import ROOT, Solver
from .store import Store
from .tomlout import table

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]


def sidecar_name(name: str) -> str:
    return f"neoc-{name}.toml"


def read_folder(folder: Path, label: str) -> tuple[dict[str, dict], list[str]]:
    """The modules neoc installed in ``folder`` (by name), and the files in it that neoc did not put there.

    A note that names something outside the folder is refused before anything in the folder is changed."""
    managed: dict[str, dict] = {}
    if not folder.is_dir():
        return managed, []
    for side in sorted(folder.glob("neoc-*.toml")):
        data, problem = _read_note(side)
        if problem:
            raise FolderError(f"{label.rstrip('/')}/{side.name} is damaged: {problem}", fix=f"delete {side.name} and the files it installed, then install again")
        managed[data["name"]] = data
    owned = {sidecar_name(n) for n in managed} | {f for d in managed.values() for f in d.get("files", [])}
    unmanaged = sorted(
        p.name for p in folder.iterdir()
        if p.name not in owned and (p.is_dir() or p.suffix in (".so", ".dylib", ".dll", ".luau", ".lua"))
    )
    return managed, unmanaged


def _read_note(side: Path) -> tuple[dict, str | None]:
    """A folder note's fields, and what is wrong with it if it is not what neoc wrote."""
    if not side.is_file():  # a folder, a dead link, or a link to a device that would be read without end
        return {}, "it is not a file neoc can read"
    try:
        data = tomllib.loads(side.read_text())
    except tomllib.TOMLDecodeError as error:
        return {}, f"it is not valid TOML ({error})"
    except safepath.UNREADABLE as error:
        return {}, safepath.why_unreadable(error)
    files = data.get("files")
    outside = next((f for f in files if not safepath.is_entry_name(f)), None) if isinstance(files, list) else None
    deps = data.get("dependencies")
    checks = [
        (not safepath.is_module_name(data.get("name")), f"it names the module {data.get('name')!r}, which is not a module name"),
        (not isinstance(files, list) or not files, "it lists no files"),
        (outside is not None, f"it lists {outside!r}, which is not a file in the folder"),
        (not _is_version(data.get("version")), f"its version {data.get('version')!r} is not a version"),
        (data.get("kind") not in ("luau", "native"), f"its kind {data.get('kind')!r} is neither luau nor native"),
        (not all(isinstance(data.get(k), str) for k in ("source", "spec", "sha256")), "its source, spec or sha256 is missing"),
        (not isinstance(data.get("requested"), bool), "it does not say whether the module was asked for"),
        (not (isinstance(deps, dict) and all(isinstance(v, str) for v in deps.values())), "its dependencies are not a table"),
    ]
    return data, next((message for failed, message in checks if failed), None)


def _is_version(text: object) -> bool:
    """Whether a note's version is one neoc writes: a version, or ``dev`` for a local module."""
    if not isinstance(text, str) or text == "dev":
        return text == "dev"
    try:
        Version.parse(text)
    except VersionError:
        return False
    return True


def install_into(ctx: Context, text: str, folder_arg: str, module: str | None = None) -> None:
    folder = (ctx.cwd / folder_arg).resolve()
    spec = specs.parse(text)
    network = ctx.network(None)
    solver = Solver(network, ctx.host)
    names = solver.module_names(spec, str(ctx.cwd))
    if not names:
        raise FolderError(f"{spec.source_id(str(ctx.cwd))} has no modules to install")
    if module is None:
        if len(names) != 1:
            raise FolderError(f"{spec.source_id(str(ctx.cwd))} has several modules: {', '.join(sorted(names))}", fix=f"add --module {sorted(names)[0]}")
        module = next(iter(names))
    managed, _ = read_folder(folder, folder_arg)
    roots = {n: d["spec"] for n, d in managed.items() if d.get("requested")}
    source = spec.source_id(str(ctx.cwd))
    if module in managed and managed[module]["source"] != source:
        raise FolderError(
            f"{folder_arg} already has {module} from {managed[module]['source']}",
            fix=f"remove it first: delete {sidecar_name(module)} and its files",
        )
    roots[module] = spec.manifest_text() if spec.kind != "file" else f"file:{spec.absolute_path(str(ctx.cwd))}"
    prefs: dict = {}

    for d in managed.values():
        if d["version"] != "dev":
            prefs.setdefault((d["source"], d["name"]), set()).add(Version.parse(d["version"]))
    resolution = Solver(network, ctx.host, prefs).solve(list(roots.items()), str(ctx.cwd))

    by_name: dict[str, list] = {}
    for p in resolution.packages.values():
        by_name.setdefault(p.name, []).append(p)
    for name, packages in sorted(by_name.items()):
        if len(packages) > 1:
            lines = []
            for p in sorted(packages, key=lambda p: str(p.version)):
                needers = [resolution.packages[r].label if r != ROOT else "you" for r in resolution.needed_by(p.key)]
                lines.append(f"  {p.label} for {', '.join(needers)}")
            raise FolderError(
                f"a folder holds one version of each module, and this needs two versions of {name}:\n" + "\n".join(lines),
                fix="use a project (neoc.toml), where both can be installed, or update the modules so they agree",
            )

    lock = lockfile.from_resolution(resolution, ctx.host, roots, {})
    ext = library_ext(ctx.host.target)
    owned = {f for d in managed.values() for f in d.get("files", [])}
    plan: dict[str, list[str]] = {}
    for key, p in lock.packages.items():
        files = [f"neoc-{p.name}.{ext}"] if p.kind == "native" else [p.name]
        plan[p.name] = files
        for f in files:
            if f not in owned and ((folder / f).exists() or (folder / f).is_symlink()):
                raise FolderError(f"{folder_arg}/{f} is already there and neoc did not install it", fix="move or delete it, then install again")
    store = Store(ctx.home)
    fetched: list[str] = []
    folder.mkdir(parents=True, exist_ok=True)
    new_names = set(plan)
    for name in sorted(set(managed) - new_names):
        for f in managed[name].get("files", []):
            _delete(folder / f)
        (folder / sidecar_name(name)).unlink(missing_ok=True)
        ctx.say(f"Removed {name} {managed[name]['version']} (nothing needs it now)")
    for key in sorted(lock.packages):
        p = lock.packages[key]
        build = p.build_for(ctx.host)
        assert build is not None
        installed = store.install(p, build, network, ctx.host.target, fetched)
        previous = managed.get(p.name)
        same = previous is not None and previous.get("sha256") == build.sha256
        unchanged = same and _intact(folder, p, build.sha256, plan[p.name][0], installed.root)
        if not unchanged:
            if p.kind == "native":
                assert installed.library is not None
                _place_file(installed.library, folder / plan[p.name][0])
            else:
                _place_tree(installed.root, p.luau_entries, folder / p.name)
        for stale in sorted(set(previous.get("files", []) if previous else []) - set(plan[p.name])):
            _delete(folder / stale)
        requested = p.name in roots
        spec_text = roots.get(p.name) or _spec_for(p)
        deps = {n: f"{lock.packages[k].source} {lock.packages[k].version}" for n, k in p.dependencies.items()}
        (folder / sidecar_name(p.name)).write_text(
            "# written by neoc module install; it says where this module came from\n"
            + table("", {
                "name": p.name, "version": p.version, "source": p.source, "kind": p.kind, "sha256": build.sha256,
                "files": plan[p.name], "requested": requested, "spec": spec_text, "dependencies": deps,
            }) + "\n"
        )
        if unchanged:
            continue
        verb = "Repaired" if same else "Updated" if previous is not None else "Installed"
        detail = f" (was {previous['version']})" if previous is not None and previous["version"] != p.version else ""
        ctx.say(f"{verb} {p.name} {p.version}{detail} → {folder_arg.rstrip('/')}/{plan[p.name][0]}")
    natives = sorted(p.name for p in lock.packages.values() if p.kind == "native")
    if natives:
        ctx.say(f"Native code runs with your full permissions; allow it when you run: --allow {','.join(natives)}")


def _spec_for(p: lockfile.LockedPackage) -> str:
    if p.source.startswith("file://"):
        return "file:" + p.source[len("file://"):]
    if p.version != "dev" and not p.source.startswith("https://"):
        return f"{p.source}#^{p.version}"
    return p.source


def _intact(folder: Path, p: lockfile.LockedPackage, sha: str, entry: str, stored: Path) -> bool:
    """Whether what neoc put in the folder for ``p`` is still as it left it: the library, or each Luau file, unchanged."""
    path = folder / entry
    if p.kind == "native":
        return _same_file(path) and sha256(path.read_bytes()) == sha
    return path.is_dir() and not path.is_symlink() and all(
        _plain(path, f) and (path / f).read_bytes() == (stored / f).read_bytes() for f in p.luau_entries
    )


def _plain(root: Path, rel: str) -> bool:
    """Whether ``root/rel`` is a plain file reached through no link (neither it nor a folder on the way is one)."""
    parts = Path(rel).parts
    steps = [root.joinpath(*parts[:i]) for i in range(1, len(parts) + 1)]
    return not any(step.is_symlink() for step in steps) and _same_file(steps[-1])


def _same_file(path: Path) -> bool:
    """Whether ``path`` is a plain file, not a link to one."""
    return path.is_file() and not path.is_symlink()


def _place_file(source: Path, destination: Path) -> None:
    """Copy a library into the folder under a temporary name, then put it in place (replacing a link, not its target)."""
    fd, temp = tempfile.mkstemp(dir=destination.parent, prefix=".neoc-")
    os.close(fd)
    try:
        shutil.copyfile(source, temp)
        os.replace(safepath.ordinary(Path(temp)), destination)
    finally:
        Path(temp).unlink(missing_ok=True)


def _place_tree(source: Path, files: list[str], destination: Path) -> None:
    """Copy a Luau module's files in beside its old copy, swap them, then remove the old one."""
    holder = Path(tempfile.mkdtemp(dir=destination.parent, prefix=".neoc-"))
    try:
        for f in files:
            target = safepath.inside(holder / "new", f)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / f, target)
        moved = destination.exists() or destination.is_symlink()
        if moved:
            os.rename(destination, holder / "old")
        try:
            os.rename(holder / "new", destination)
        finally:  # if the new copy could not be put in place, the old one goes back
            if moved and not (destination.exists() or destination.is_symlink()): os.rename(holder / "old", destination)  # noqa: E701
    finally:
        shutil.rmtree(holder, ignore_errors=True)


def _delete(path: Path) -> None:
    """Remove a file or folder neoc put in a folder. A link is removed itself; what it points to is never touched."""
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def list_folder(ctx: Context, folder_arg: str) -> None:
    folder = (ctx.cwd / folder_arg)
    if not folder.is_dir():
        raise FolderError(f"{folder_arg} is not a folder")
    managed, unmanaged = read_folder(folder, folder_arg)
    for name, d in managed.items():
        how = "requested" if d.get("requested") else "needed by " + ", ".join(
            sorted(n for n, other in managed.items() if name in other.get("dependencies", {}))
        )
        ctx.say(f"{name} {d['version']}  {d['source']}  {d['kind']}  {how}")
    for f in unmanaged:
        ctx.say(f"{f}  unmanaged (not installed by neoc)")
    if not managed and not unmanaged:
        ctx.say("No modules")


def init_from(ctx: Context, folder_arg: str) -> None:
    from . import manifest as manifests

    if (ctx.cwd / manifests.FILE).exists():
        raise FolderError(f"{manifests.FILE} already exists here", fix="add the folder's modules to it with neoc add")
    managed, unmanaged = read_folder(ctx.cwd / folder_arg, folder_arg)
    requested = {n: d for n, d in managed.items() if d.get("requested")}
    if not requested:
        raise FolderError(f"{folder_arg} has no modules installed by neoc", fix="neoc init --from needs the neoc-<name>.toml files neoc module install writes")
    lines = ["[dependencies]"]
    for name, d in sorted(requested.items()):
        spec = d["spec"]
        parsed = specs.parse(spec)
        if parsed.kind == "forge" and parsed.requirement is None and d["version"] != "dev":
            spec = parsed.with_requirement(Requirement.parse(f"^{d['version']}")).manifest_text()
        lines.append(f'{name} = "{spec}"')
    (ctx.cwd / manifests.FILE).write_text("\n".join(lines) + "\n")
    ctx.say(f"Found {len(managed)} module(s) in {folder_arg}; wrote neoc.toml with:")
    for line in lines[1:]:
        ctx.say(f"  {line}")
    for f in unmanaged:
        ctx.say(f"note: {folder_arg}/{f} was not installed by neoc, so neoc.toml cannot say where it came from")
    natives = sorted(n for n, d in requested.items() if d["kind"] == "native")
    ctx.say("Next: neoc install" + (f"; allow native modules with neoc add <source> ({', '.join(natives)})" if natives else ""))
