"""What the user does with a project: add, remove, update, install, list, why — and what ``run`` does first.

Every command prints what changed in the user's words. Every refusal changes nothing on disk.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import lock as lockfile
from . import manifest as manifests
from . import safepath
from . import specifier as specs
from .errors import LockError, NeocError, ResolutionError, SourceError, SpecifierError
from .index import Host
from .network import Mirror, Network, load_world, parse_mirrors
from .runtime import Tree, TreeModule
from .solver import ROOT, Resolution, Solver
from .store import Store, install_all

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]


@dataclass
class Context:
    cwd: Path
    home: Path
    env: dict[str, str]
    host: Host
    world: dict
    ask: Callable[[str], str | None]           # returns the answer, or None when there is no terminal to ask at
    out: list[str] = field(default_factory=list)
    echo: bool = False

    def say(self, line: str = "") -> None:
        line = specs.scrub(line)  # nothing printed carries a source's secret, whatever it came from
        self.out.append(line)
        if self.echo:
            print(line, flush=True)  # as it happens, so a question comes after what it is about

    def network(self, manifest: manifests.Manifest | None) -> Network:
        return Network(self.world, self.mirrors(manifest), self.env)

    def mirrors(self, manifest: manifests.Manifest | None) -> list[Mirror]:
        found: list[Mirror] = []
        if manifest is not None:
            found += parse_mirrors(manifest.mirrors, str(manifest.path))
        config = self.home / "config.toml"
        if config.is_file():
            try:
                data = tomllib.loads(config.read_text())
            except (tomllib.TOMLDecodeError, *safepath.UNREADABLE) as error:
                raise SourceError(f"{config} is not valid TOML: {safepath.why_unreadable(error)}") from None
            found += parse_mirrors(data.get("mirrors", {}), str(config))
        return found


def make_host(env: dict[str, str], world: dict) -> Host:
    neoc = env.get("NEOC_VERSION", "0.2.0")
    target = env.get("NEOC_TARGET", "aarch64-apple-darwin")
    abi = Network(world, [], env).abi_of(neoc)
    return Host(neoc, abi, target)


def make_context(cwd: Path, env: dict[str, str], ask: Callable[[str], str | None]) -> Context:
    world = load_world(env)
    home = Path(env.get("NEOC_HOME", str(Path.home() / ".neoc")))
    return Context(cwd, home, env, make_host(env, world), world, ask)


# --- resolving ----------------------------------------------------------------------------------------------------


def _resolve(ctx: Context, manifest: manifests.Manifest, deps: dict[str, str], prefs) -> Resolution:
    solver = Solver(ctx.network(manifest), ctx.host, prefs)
    return solver.solve(list(deps.items()), manifest.directory)


def sync(ctx: Context, manifest: manifests.Manifest, locked: bool = False) -> lockfile.Lock:
    """Make neoc.lock match neoc.toml. Without changes to neoc.toml this reads nothing from the network."""
    directory = Path(manifest.directory)
    lock = lockfile.read(directory)
    if lock is not None:
        reason = lock.stale_reason(manifest.dependencies, ctx.host, manifest.directory)
        if reason is None:
            return lock
        if locked:
            raise LockError(f"neoc.lock is out of date: {reason}", fix="run neoc install without --locked, and commit the new neoc.lock")
    elif locked:
        if not manifest.dependencies:
            return lockfile.Lock(ctx.host.neoc, ctx.host.abi, {}, {}, {})
        raise LockError("there is no neoc.lock, and --locked forbids writing one", fix="run neoc install, and commit neoc.lock")
    prefs = lock.preferred() if lock else {}
    resolution = _resolve(ctx, manifest, manifest.dependencies, prefs)
    new = lockfile.from_resolution(resolution, ctx.host, manifest.dependencies, lock.grants if lock else {}, lock)
    dropped = _drop_permissions(manifest, lock, new)
    _report_changes(ctx, lock, new, resolution, dropped)
    lockfile.write(directory, new)
    return new


def tree_for(ctx: Context, manifest: manifests.Manifest, lock: lockfile.Lock) -> Tree:
    network = ctx.network(manifest)
    installed, fetched = install_all(lock, Store(ctx.home), network, ctx.host)
    for label in fetched:
        ctx.say(f"Fetched {label}")
    modules = {
        key: TreeModule(key, p.name, p.version, p.source, p.kind, installed[key].root, installed[key].library, p.luau_entries)
        for key, p in lock.packages.items()
    }
    return Tree(modules, lock.edges(), list(manifest.allow), dict(lock.grants))


def _drop_permissions(manifest: manifests.Manifest, old: lockfile.Lock | None, new: lockfile.Lock) -> set[str]:
    """Take out of ``allow`` the permissions neoc gave for native modules the new tree no longer has, and save
    neoc.toml if that changed it. Names the user allowed without neoc's prompt are left alone."""
    dropped = set(old.grants if old else {}) - set(new.grants)
    if dropped & set(manifest.allow):
        manifests.set_allow(manifest, [a for a in manifest.allow if a not in dropped])
        manifest.save()
    return dropped


def _report_changes(
    ctx: Context, old: lockfile.Lock | None, new: lockfile.Lock, resolution: Resolution | None, dropped: set[str]
) -> None:
    before = {} if old is None else {p.key: p for p in old.packages.values()}
    after = {p.key: p for p in new.packages.values()}
    gone = [before[k] for k in sorted(before) if k not in after]
    came = [after[k] for k in sorted(after) if k not in before]
    for package in list(came):
        replaced = next((g for g in gone if g.source == package.source and g.name == package.name), None)
        if replaced is not None:
            ctx.say(f"Updated {package.name} {replaced.version} → {package.version}")
            gone.remove(replaced)
            came.remove(package)
    for package in came:
        ctx.say(f"Added {package.name} {package.version} ({package.kind})")
    for package in gone:
        ctx.say(f"Removed {package.name} {package.version}" + (", and its permission" if package.name in dropped else ""))
    if resolution is not None:
        for note in resolution.notes:
            ctx.say(f"note: {note}")


def _ungranted(lock: lockfile.Lock, allow: list[str]) -> list[lockfile.LockedPackage]:
    seen: dict[str, lockfile.LockedPackage] = {}
    for p in lock.packages.values():
        if p.kind == "native" and not (p.name in allow and lock.grants.get(p.name) == p.source):
            seen.setdefault(p.name, p)
    return [seen[n] for n in sorted(seen)]


def _needed_by(lock: lockfile.Lock, key: str) -> str:
    if key in lock.resolved.values():
        return "your project"
    parents = sorted(lock.packages[r].label for r, deps in lock.edges().items() if r != ROOT and key in deps.values())
    return ", ".join(parents)


def _confirm_native(ctx: Context, lock: lockfile.Lock, allow: list[str], yes: bool) -> list[lockfile.LockedPackage]:
    """Ask once for every native module that would be added without permission. Raises when refused."""
    pending = _ungranted(lock, allow)
    if not pending:
        return []
    width = max(len(p.name) for p in pending)
    lines = ["This adds native code, which runs with your full permissions:"]
    for p in pending:
        lines.append(f"  {p.name.ljust(width)}  {p.source}  (needed by {_needed_by(lock, p.key)})")
    for line in lines:
        ctx.say(line)
    if yes:
        return pending
    answer = ctx.ask("Allow? [y/N] ")
    if answer is None:
        raise NeocError("neoc needs your answer to allow native code, and there is no terminal to ask at; nothing was changed", fix="run it at a terminal, or pass --yes")
    if answer.strip().lower() not in ("y", "yes"):
        raise NeocError("not allowed; nothing was changed")
    return pending


# --- commands -----------------------------------------------------------------------------------------------------


def add(ctx: Context, text: str, module: str | None = None, yes: bool = False) -> None:
    spec = specs.parse(text)
    path = manifests.find(ctx.cwd)
    manifest = manifests.load(path) if path else manifests.Manifest(ctx.cwd / manifests.FILE, "")
    network = ctx.network(manifest)
    solver = Solver(network, ctx.host)
    names = solver.module_names(spec, manifest.directory)
    if module is not None:
        if module not in names:
            raise SpecifierError(f"{spec.source_id(manifest.directory)} has no module {module} (it has: {', '.join(sorted(names)) or 'none'})")
        name = module
    elif len(names) == 1:
        name = next(iter(names))
    elif not names:
        raise SpecifierError(f"{spec.source_id(manifest.directory)} has no modules to add")
    else:
        raise SpecifierError(
            f"{spec.source_id(manifest.directory)} has several modules: {', '.join(sorted(names))}",
            fix=f"choose one: neoc add {text} --module {sorted(names)[0]}",
        )
    existing = manifest.dependencies.get(name)
    source = spec.source_id(manifest.directory)
    if existing is not None:
        existing_source = specs.parse(existing).source_id(manifest.directory)
        if existing_source != source:
            raise SpecifierError(
                f"{name} is already {existing_source}; a project has one module of each name",
                fix=f"neoc remove {name} first if you mean to replace it",
            )
    unchanged = existing is not None and spec.requirement is None and spec.index_sha256 in (None, specs.parse(existing).index_sha256)
    deps = dict(manifest.dependencies)
    deps[name] = existing if unchanged else spec.manifest_text()
    old = lockfile.read(Path(manifest.directory))
    prefs = old.preferred() if old else {}
    resolution = Solver(network, ctx.host, prefs).solve(list(deps.items()), manifest.directory)
    chosen = resolution.packages[resolution.edges[ROOT][name]]
    if spec.kind == "forge" and spec.requirement is None and not unchanged:
        from .semver import Requirement

        deps[name] = spec.with_requirement(Requirement.parse(f"^{chosen.version}")).manifest_text()
    grants = dict(old.grants) if old else {}
    new = lockfile.from_resolution(resolution, ctx.host, deps, grants, old)
    if unchanged and not _ungranted(new, manifest.allow):
        ctx.say(f"{name} is already a dependency ({existing})")
        return
    pending = _confirm_native(ctx, new, manifest.allow, yes)
    # nothing has been written yet: from here on, write everything
    if not manifest.path.exists():
        manifest.path.write_text("")
        ctx.say(f"Wrote {manifests.FILE}")
    manifests.set_dependency(manifest, name, deps[name])
    allow = list(manifest.allow)
    for p in pending:
        new.grants[p.name] = p.source
        if p.name not in allow:
            allow.append(p.name)
    if allow != manifest.allow:
        manifests.set_allow(manifest, allow)
    manifest.save()
    dropped = _drop_permissions(manifest, old, new)
    lockfile.write(Path(manifest.directory), new)
    previous = next((p for p in (old.packages.values() if old else []) if old and old.resolved.get(name) == p.key), None)
    if previous is not None and previous.version != chosen.display_version:
        ctx.say(f"Updated {chosen.name} {previous.version} → {chosen.display_version} ({deps[name]})")
    elif previous is not None:
        ctx.say(f"Changed {chosen.name} to {deps[name]}")
    else:
        ctx.say(f"Added {chosen.name} {chosen.display_version} ({chosen.kind}) from {chosen.source}")
    for key in sorted(new.packages):
        p = new.packages[key]
        if key != chosen.key and (old is None or key not in old.packages):
            ctx.say(f"  └─ {p.name} {p.version} ({p.kind})  needed by {_needed_by(new, key)}")
    for gone in sorted(dropped):
        ctx.say(f"Removed the permission for {gone} (nothing needs it now)")
    for note in resolution.notes:
        ctx.say(f"note: {note}")


def remove(ctx: Context, name: str) -> None:
    manifest = _require_manifest(ctx)
    lock = lockfile.read(Path(manifest.directory))
    if name not in manifest.dependencies:
        if lock is not None:
            holders = [p for p in lock.packages.values() if p.name == name]
            if holders:
                needed = _needed_by(lock, holders[0].key)
                raise NeocError(f"{name} is not in neoc.toml; it is installed because {needed} needs it", fix=f"remove {needed.split(' ')[0]} instead")
        raise NeocError(f"{name} is not a dependency of this project")
    deps = {k: v for k, v in manifest.dependencies.items() if k != name}
    resolution = _resolve(ctx, manifest, deps, lock.preferred() if lock else {})
    new = lockfile.from_resolution(resolution, ctx.host, deps, lock.grants if lock else {}, lock)
    manifests.remove_dependency(manifest, name)
    manifest.save()
    dropped = _drop_permissions(manifest, lock, new)
    lockfile.write(Path(manifest.directory), new)
    before = lock.packages if lock else {}
    for key in sorted(set(before) - set(new.packages)):
        p = before[key]
        suffix = ", and its permission" if p.name in dropped else ""
        ctx.say(f"Removed {p.name} {p.version}{suffix}" if p.name == name else f"Removed {p.name} {p.version} (nothing else needs it){suffix}")


def update(ctx: Context, names: list[str], yes: bool = False) -> None:
    manifest = _require_manifest(ctx)
    lock = lockfile.read(Path(manifest.directory))
    prefs = lock.preferred() if lock else {}
    if names:
        known = {p.name for p in lock.packages.values()} if lock else set()
        unknown = [n for n in names if n not in known]
        if unknown:
            raise NeocError(f"{', '.join(unknown)} is not in this project's tree")
        prefs = {k: v for k, v in prefs.items() if k[1] not in names}
    else:
        prefs = {}
    resolution = _resolve(ctx, manifest, manifest.dependencies, prefs)
    new = lockfile.from_resolution(
        resolution, ctx.host, manifest.dependencies, lock.grants if lock else {}, lock, frozenset(names) if names else None
    )
    pending = _confirm_native(ctx, new, manifest.allow, yes)
    for p in pending:
        new.grants[p.name] = p.source
    if pending:
        manifests.set_allow(manifest, list(dict.fromkeys(manifest.allow + [p.name for p in pending])))
        manifest.save()
    dropped = _drop_permissions(manifest, lock, new)
    before = len(ctx.out)
    _report_changes(ctx, lock, new, resolution, dropped)
    if len(ctx.out) == before:
        ctx.say("Everything is up to date")
    lockfile.write(Path(manifest.directory), new)


def install(ctx: Context, locked: bool = False) -> None:
    manifest = _require_manifest(ctx)
    lock = sync(ctx, manifest, locked)
    tree_for(ctx, manifest, lock)
    ctx.say(f"{len(lock.packages)} module(s) ready")


def list_tree(ctx: Context, tree: bool) -> None:
    manifest = _require_manifest(ctx)
    lock = sync(ctx, manifest)
    if not lock.packages:
        ctx.say("No dependencies")
        return

    def line(p: lockfile.LockedPackage) -> str:
        status = ""
        if p.kind == "native":
            status = "allowed" if (p.name in manifest.allow and lock.grants.get(p.name) == p.source) else "not allowed"
        return f"{p.name} {p.version}  {p.source}  {p.kind}" + (f"  {status}" if status else "")

    if not tree:
        for key in sorted(lock.packages):
            ctx.say(line(lock.packages[key]))
        return

    def walk(key: str, depth: int) -> None:  # no cycles: the solver refuses them
        p = lock.packages[key]
        ctx.say(("  " * depth) + ("└─ " if depth else "") + line(p))
        for child in sorted(p.dependencies.values()):
            walk(child, depth + 1)

    for key in sorted(lock.resolved.values()):
        walk(key, 0)


def why(ctx: Context, name: str) -> None:
    manifest = _require_manifest(ctx)
    lock = sync(ctx, manifest)
    keys = sorted(k for k, p in lock.packages.items() if p.name == name)
    if not keys:
        raise NeocError(f"{name} is not in this project's tree")
    resolution = Resolution({}, lock.edges())
    for key in keys:
        chain = resolution.chain(key)
        labels = [lock.packages[k].label for k in reversed(chain[1:])] + ["your project"]
        ctx.say(" ← ".join(labels))


def _require_manifest(ctx: Context) -> manifests.Manifest:
    path = manifests.find(ctx.cwd)
    if path is None:
        raise NeocError("there is no neoc.toml here or in any folder above", fix="neoc add <source> creates one")
    return manifests.load(path)


__all__ = ["Context", "make_context", "add", "remove", "update", "install", "list_tree", "why", "sync", "tree_for", "ResolutionError"]
