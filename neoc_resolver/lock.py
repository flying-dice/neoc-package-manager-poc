"""neoc.lock: the resolved tree, exactly. Written whole by neoc, committed by the user, never edited by hand.

It records, for every module in the tree, the version chosen, where it came from (tag and commit, so a moved tag is
noticed), and the build and checksum for *every* platform the release has for this neoc's ABI, so a lockfile
written on a Mac installs on a Linux node with no re-resolution. The dependency edges of every module are kept, so the
tree can be rebuilt without the network: that is what ``require`` searches and what ``compile``/``bundle`` freeze.
"""

from __future__ import annotations

import os
import posixpath
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import safepath, tomlout
from . import specifier as specs
from .errors import IntegrityError, LockError, SourceError
from .index import Host
from .semver import Version
from .solver import ROOT, Package, Resolution

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]

FILE = "neoc.lock"
FORMAT = 1


@dataclass
class LockedBuild:
    target: str
    abi: str | None
    file: str
    sha256: str
    url: str


@dataclass
class LockedPackage:
    key: str
    name: str
    version: str
    source: str
    kind: str
    tag: str = ""
    commit: str = ""
    index_sha256: str = ""
    path: str = ""                       # file: modules: the folder, absolute
    luau_files: list[str] = field(default_factory=list)
    dependencies: dict[str, str] = field(default_factory=dict)
    builds: list[LockedBuild] = field(default_factory=list)

    @property
    def label(self) -> str:
        return f"{self.name} {self.version}"

    @property
    def luau_entries(self) -> list[str]:
        """The Luau files a Luau module is made of: those listed, or ``init.luau`` when none are (none for native code)."""
        return [] if self.kind == "native" else self.luau_files or ["init.luau"]

    @property
    def is_local(self) -> bool:
        return self.source.startswith("file://")

    def build_for(self, host: Host) -> LockedBuild | None:
        if self.kind == "luau":
            return next((b for b in self.builds if b.target == "any"), None)
        return next((b for b in self.builds if b.target == host.target and b.abi == host.abi), None)

    def build_for_target(self, target: str) -> LockedBuild | None:
        if self.kind == "luau":
            return next((b for b in self.builds if b.target == "any"), None)
        return next((b for b in self.builds if b.target == target), None)


@dataclass
class Lock:
    neoc: str
    abi: str
    dependencies: dict[str, str]           # neoc.toml's [dependencies] when this was written
    resolved: dict[str, str]               # name -> package key, for the project's own code
    packages: dict[str, LockedPackage]
    grants: dict[str, str] = field(default_factory=dict)   # module name -> the source its permission was given for

    def edges(self) -> dict[str, dict[str, str]]:
        edges = {ROOT: dict(self.resolved)}
        for key, package in self.packages.items():
            edges[key] = dict(package.dependencies)
        return edges

    def preferred(self) -> dict[tuple[str, str], set[Version]]:
        prefs: dict[tuple[str, str], set[Version]] = {}
        for p in self.packages.values():
            if p.version != "dev":
                prefs.setdefault((p.source, p.name), set()).add(Version.parse(p.version))
        return prefs

    def stale_reason(self, dependencies: dict[str, str], host: Host, base: str) -> str | None:
        from . import specifier as specs

        def norm(d: dict[str, str]) -> dict[str, str]:
            return {k: specs.parse(v).manifest_text() for k, v in d.items()}

        if norm(self.dependencies) != norm(dependencies):
            return "neoc.toml's dependencies changed since neoc.lock was written"
        for name, text in sorted(dependencies.items()):
            spec = specs.parse(text)
            locked = self.packages[self.resolved[name]].source
            if spec.kind == "file" and spec.source_id(base) != locked:
                return f"neoc.toml's {name} is {spec.source_id(base)}, and neoc.lock has it at {locked}"
        if self.abi != host.abi:
            return f"neoc.lock was written for neoc {self.neoc}, whose native modules differ from this neoc's ({host.neoc})"
        # a local module that is broken is reported only when nothing else changed: if another change means
        # resolving again, the broken module may no longer be needed, and resolving says so if it still is
        broken: list[SourceError] = []
        for _, p in sorted(self.packages.items()):
            try:
                reason = self._local_change(p, host) if p.is_local else None
            except SourceError as error:
                broken.append(error)
                continue
            if reason:
                return reason
        if broken:
            raise broken[0]
        return None

    def _local_change(self, p: LockedPackage, host: Host) -> str | None:
        """How a local module's own dependencies no longer match what neoc.lock resolved for it, if they do not."""
        from . import specifier as specs
        from .network import local_dependencies, local_library, local_module_names

        if not Path(p.path).is_dir():
            return f"{p.name}'s folder {p.path} has gone"
        if p.kind == "luau" and p.name not in local_module_names(p.path, host):
            raise SourceError(f"{p.path} no longer holds the Luau module {p.name}", fix=f"put its init.luau and its neoc.toml's [module] name = \"{p.name}\" back")
        gone = next((b.file for b in p.builds if p.kind == "native" and not Path(b.file).is_file()), None)
        if gone is not None:
            if local_library(p.path, p.name, host) is None:
                raise SourceError(f"{p.name}'s library ({gone}) has gone", fix=f"rebuild it, or put a library for {p.name} in {p.path}")
            return f"{p.name}'s library {gone} has gone"
        declared = local_dependencies(p.path)
        for name in sorted(set(declared) | set(p.dependencies)):
            if name not in declared:
                return f"{p.name} no longer needs {name}"
            if name not in p.dependencies:
                return f"{p.name} now needs {name}"
            spec = specs.parse(declared[name])
            target = self.packages[p.dependencies[name]]
            fits = spec.requirement is None or target.is_local or spec.requirement.matches(Version.parse(target.version))
            if spec.source_id(p.path) != target.source or not fits:
                return f"{p.name} now needs {name} = {declared[name]!r}"
        return None


def release_url(source: str, tag: str, file: str) -> str:
    if source.startswith("github:"):
        return f"https://github.com/{source[7:]}/releases/download/{tag}/{file}"
    if source.startswith("gitlab:"):
        return f"https://gitlab.com/{source[7:]}/-/releases/{tag}/downloads/{file}"
    if source.startswith("github+https://"):
        return f"{source[7:]}/releases/download/{tag}/{file}"
    if source.startswith("gitlab+https://"):
        return f"{source[7:]}/-/releases/{tag}/downloads/{file}"
    return source + file  # an https: folder


def from_resolution(
    resolution: Resolution, host: Host, dependencies: dict[str, str], grants: dict[str, str],
    previous: Lock | None = None, accept: frozenset[str] | None = frozenset(),
) -> Lock:
    """The lock for a resolution. A package that ``previous`` already locked at the same version and source keeps the
    commit and checksums recorded there: a release that changed since is refused unless its name is in ``accept``
    (what ``neoc update`` was asked to update; None accepts everything)."""
    packages: dict[str, LockedPackage] = {}
    for key, p in sorted(resolution.packages.items()):
        packages[key] = _locked(p, resolution.edges.get(key, {}), host)
        old = previous.packages.get(key) if previous else None
        if old is not None and not old.is_local and accept is not None and p.name not in accept:
            packages[key] = _kept(old, packages[key])
    # a permission stays while a module of that name is in the tree, even if its source changed: then it is the
    # record of what was allowed, so neoc can say "allowed from X, but this comes from Y"
    names = {p.name for p in packages.values()}
    kept = {n: s for n, s in grants.items() if n in names}
    return Lock(host.neoc, host.abi, dict(dependencies), dict(resolution.edges.get(ROOT, {})), packages, kept)


def _kept(old: LockedPackage, new: LockedPackage) -> LockedPackage:
    """``new`` with ``old``'s provenance, after checking that the release has not changed since ``old`` was locked."""
    if new.commit != old.commit:
        raise IntegrityError(moved_message(old.source, old.tag, new.commit, old.commit), fix=f"run `neoc update {old.name}` if the move is expected")
    recorded = {(b.target, b.abi): b for b in old.builds}
    if any((b.target, b.abi) in recorded and recorded[(b.target, b.abi)].sha256 != b.sha256 for b in new.builds):
        raise IntegrityError(
            f"{old.label}'s files in release {old.tag} of {old.source} were replaced after neoc.lock was written",
            fix=f"if the new files are expected, run `neoc update {old.name}`; otherwise ask the publisher why the release changed",
        )
    added = [b for b in new.builds if (b.target, b.abi) not in recorded]  # a platform the release did not have before
    new.builds = sorted(old.builds + added, key=lambda b: b.target)
    new.index_sha256 = old.index_sha256
    return new


def moved_message(source: str, tag: str, now: str, recorded: str) -> str:
    return f"release {tag} of {source} now points at commit {now}, not {recorded} as neoc.lock records"


def _locked(p: Package, deps: dict[str, str], host: Host) -> LockedPackage:
    builds = []
    for b in p.module.builds:
        if p.kind == "native" and b.abi != host.abi:
            continue  # other neoc versions' builds are not this lock's business
        url = b.file if p.is_local else release_url(p.source, p.release.tag if p.release else "", b.file)
        builds.append(LockedBuild(b.target, b.abi, b.file, b.sha256, url))
    return LockedPackage(
        key=p.key,
        name=p.name,
        version=p.display_version,
        source=p.source,
        kind=p.kind,
        tag=p.release.tag if p.release else "",
        commit=p.release.commit if p.release else "",
        index_sha256=p.release.index_sha256 if p.release else "",
        path=p.module.local_dir or "",
        luau_files=list(p.module.luau_files),
        dependencies=dict(sorted(deps.items())),
        builds=sorted(builds, key=lambda b: b.target),
    )


def dumps(lock: Lock, base: str) -> str:
    """neoc.lock's text. A local module's folder is written relative to ``base``, the folder neoc.lock is in, so the
    project can be moved or checked out elsewhere with its local modules."""
    to = _Portable(base)
    out = [
        "# neoc.lock: written by neoc. Commit it; do not edit it.",
        tomlout.table("", {"version": FORMAT, "neoc": lock.neoc, "abi": lock.abi}),
        "",
        tomlout.table("dependencies", dict(sorted(lock.dependencies.items()))),
        "",
        tomlout.table("resolved", {k: to.key(v) for k, v in sorted(lock.resolved.items())}),
        "",
        tomlout.table("grants", {k: to.source(v) for k, v in sorted(lock.grants.items())}),
    ]
    for p in lock.packages.values():
        local = to.path if p.is_local else str
        fields = {
            "key": to.key(p.key), "name": p.name, "version": p.version, "source": to.source(p.source), "kind": p.kind,
        }
        for optional in ("tag", "commit", "index_sha256"):
            if getattr(p, optional):
                fields[optional] = getattr(p, optional)
        if p.path:
            fields["path"] = local(p.path)
        if p.luau_files:
            fields["luau_files"] = p.luau_files
        fields["dependencies"] = {k: to.key(v) for k, v in p.dependencies.items()}
        fields["builds"] = [
            {k: v for k, v in (("target", b.target), ("abi", b.abi), ("file", local(b.file)), ("sha256", b.sha256), ("url", local(b.url))) if v is not None}
            for b in p.builds
        ]
        out += ["", tomlout.array_table("package", fields)]
    return "\n".join(out) + "\n"


def loads(text: str, where: str, base: str) -> Lock:
    """Read neoc.lock's text; ``base`` is the folder it is in, which its local modules' folders are relative to."""
    to = _Absolute(base)
    try:
        data = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, RecursionError) as error:
        raise LockError(f"{where} is damaged ({safepath.why_unreadable(error)})", fix="delete it and run neoc install to write it again") from None
    if data.get("version") != FORMAT:
        raise LockError(f"{where} is format {data.get('version')!r}, which this neoc does not read", fix="upgrade neoc, or delete it and run neoc install")
    damaged = lambda problem: LockError(f"{where} is damaged: {problem}", fix="delete it and run neoc install")  # noqa: E731
    problem = _shape(data, _LOCK_REQUIRED, _LOCK_OPTIONAL)
    if problem:
        raise damaged(f"it {problem}")
    problem = next((f"it asks for {k} as {v!r}, which is not a source" for k, v in data["dependencies"].items() if not isinstance(v, str)), None)
    problem = problem or next((f"it resolves {k} to {v!r}, which is not a package" for k, v in data["resolved"].items() if not _is_key(v)), None)
    problem = problem or next(
        (f"it gives {k}'s permission to {v!r}, which is not a source" for k, v in data.get("grants", {}).items() if not isinstance(v, str)), None
    )
    if problem:
        raise damaged(problem)
    unresolved = next((name for name in data["dependencies"] if name not in data["resolved"]), None)
    if unresolved is not None:
        raise damaged(f"it does not say which package {unresolved} is")
    packages = {}
    for number, raw in enumerate(data.get("package", []), start=1):
        raw = raw if isinstance(raw, dict) else {}
        label = repr(raw["key"]) if isinstance(raw.get("key"), str) else f"number {number}"
        problem = _package_shape(raw)
        if problem:
            raise damaged(f"package {label} {problem}")
        source = to.source(raw["source"])
        local = to.path if source.startswith("file://") else str
        builds = [LockedBuild(b["target"], b.get("abi"), local(b["file"]), b["sha256"], local(b.get("url", ""))) for b in raw["builds"]]
        p = LockedPackage(
            key=to.key(raw["key"]), name=raw["name"], version=raw["version"], source=source, kind=raw["kind"],
            tag=raw.get("tag", ""), commit=raw.get("commit", ""), index_sha256=raw.get("index_sha256", ""),
            path=local(raw.get("path", "")), luau_files=list(raw.get("luau_files", [])),
            dependencies={k: to.key(v) for k, v in raw.get("dependencies", {}).items()}, builds=builds,
        )
        problem = _unsafe(p)
        if problem:
            raise damaged(f"package {p.key!r} {problem}")
        packages[p.key] = p
    resolved = {k: to.key(v) for k, v in data["resolved"].items()}
    grants = {k: to.source(v) for k, v in data.get("grants", {}).items()}
    lock = Lock(data["neoc"], data["abi"], dict(data["dependencies"]), resolved, packages, grants)
    for requirer, deps in lock.edges().items():
        for name, key in deps.items():
            if key not in packages:
                raise LockError(f"{where} is damaged: {requirer} needs {name} as {key!r}, which it does not list", fix="delete it and run neoc install")
    return lock


_LOCK_REQUIRED = {"neoc": str, "abi": str, "dependencies": dict, "resolved": dict}
_LOCK_OPTIONAL = {"grants": dict, "package": list}
_PACKAGE_REQUIRED = {"key": str, "name": str, "version": str, "source": str, "kind": str, "builds": list}
_PACKAGE_OPTIONAL = {"tag": str, "commit": str, "index_sha256": str, "path": str, "luau_files": list, "dependencies": dict}
_BUILD_REQUIRED = {"target": str, "file": str, "sha256": str}
_BUILD_OPTIONAL = {"abi": str, "url": str}
_TYPE_NAMES = {str: "string", list: "array", dict: "table"}


def _shape(table: object, required: dict, optional: dict) -> str | None:
    """What is wrong with the shape of one table of neoc.lock: a missing field, or a field of the wrong type."""
    table = table if isinstance(table, dict) else {}
    for field, kind in {**required, **optional}.items():
        missing = field not in table
        if (missing and field in required) or not (missing or isinstance(table[field], kind)):
            return f"has no {field}" if missing else f"has a {field} that is not a {_TYPE_NAMES[kind]}"
    return None


def _is_key(value: object) -> bool:
    """A package key: its name, version and source, separated by spaces."""
    return isinstance(value, str) and len(value.split(" ", 2)) == 3


def _package_shape(raw: dict) -> str | None:
    problem = _shape(raw, _PACKAGE_REQUIRED, _PACKAGE_OPTIONAL)
    if problem:
        return problem
    if not _is_key(raw["key"]):
        return "has a key that is not a name, a version and a source"
    needs = next((f"needs {k} as {v!r}, which is not a package" for k, v in raw.get("dependencies", {}).items() if not _is_key(v)), None)
    return needs or next((f"has a build that {p}" for p in (_shape(b, _BUILD_REQUIRED, _BUILD_OPTIONAL) for b in raw["builds"]) if p), None)


def _unsafe(p: LockedPackage) -> str | None:
    """Why a package's names could reach outside the store or a shipped app, if they could."""
    outside = next((f for f in p.luau_files if not safepath.is_relative_file(f)), None)
    checks = [
        (not safepath.is_module_name(p.name), f"is named {p.name!r}, which is not a module name"),
        (not (p.source.startswith("file:") or specs.is_valid(p.source)), "comes from a source neoc does not accept"),
        (outside is not None, f"lists the file {outside!r}, which is not a path inside the module"),
        (any(not safepath.is_sha256(b.sha256) for b in p.builds), "has a build whose sha256 is not a sha256 checksum"),
    ]
    return next((message for failed, message in checks if failed), None)


class _Portable:
    """In memory a local module is ``file:///abs/path``; in neoc.lock it is ``file:rel/path`` from neoc.lock's folder."""

    def __init__(self, base: str):
        self.base = base

    def path(self, path: str) -> str:
        return posixpath.relpath(path, self.base) if posixpath.isabs(path) else path  # a shipped app's lib/… already is

    def source(self, source: str) -> str:
        return "file:" + self.path(source[len("file://"):]) if source.startswith("file://") else source

    def key(self, key: str) -> str:
        name, version, source = key.split(" ", 2)
        return f"{name} {version} {self.source(source)}"


class _Absolute(_Portable):
    """The other way: ``file:rel/path`` from neoc.lock's folder back to ``file:///abs/path``. An absolute path (written
    by an earlier neoc) is kept as it is."""

    def path(self, written: str) -> str:
        return posixpath.normpath(posixpath.join(self.base, written)) if written else written

    def source(self, source: str) -> str:
        return "file://" + self.path(source[len("file:"):]) if source.startswith("file:") and not source.startswith("file://") else source


def read(directory: Path) -> Lock | None:
    path = directory / FILE
    if not (path.exists() or path.is_symlink()):
        return None
    if not path.is_file():  # a folder, a dead link, or a link to a device that would be read without end
        raise LockError(f"{path} is damaged: it is not a file neoc can read", fix="delete it and run neoc install")
    try:
        text = path.read_text()
    except safepath.UNREADABLE as error:  # not UTF-8 text
        raise LockError(f"{path} is damaged: {safepath.why_unreadable(error)}", fix="delete it and run neoc install") from None
    return loads(text, str(path), str(directory))


def write(directory: Path, lock: Lock) -> None:
    """Write neoc.lock whole under a temporary name, then put it in place, so an interruption keeps the old one."""
    text = dumps(lock, str(directory))
    fd, temp = tempfile.mkstemp(dir=directory, prefix=f".{FILE}.")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(safepath.ordinary(Path(temp)), directory / FILE)
    finally:
        Path(temp).unlink(missing_ok=True)
