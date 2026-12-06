"""Choosing one version of every module in the tree.

The rule (Cargo's): a module may appear more than once in a tree only in versions that are *not* semver-compatible
with each other. Every requirement on a compatible range shares one version: the newest that satisfies them all.
``^0.1.2`` and ``^0.1.5`` get one ``0.1.x``; ``^0.1`` and ``^0.2`` get one of each, and each requirer gets its own.

Preference order for each requirement, which is what makes resolution stable from run to run:
1. a version already chosen elsewhere in the tree that satisfies it (no needless second copy);
2. the version the lockfile has, unless the user asked to update this module;
3. the newest version that satisfies it, has a build for this neoc and platform, and is not yanked.

A yanked version is only ever used because the lockfile already has it. A prerelease is only used when the range
names a prerelease of the same version (Cargo). When the choices run out the search backtracks; when every path
fails, the error describes the conflict that got furthest, naming who needs what.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import specifier as specs
from .errors import IntegrityError, ResolutionError, SourceError
from .index import Candidate, Host, ModuleRelease, Offer, Release, offer_from_releases
from .network import Network, local_module, local_module_names
from .semver import Requirement, Version, compat_key, compat_label

ROOT = "(project)"
ANY = Requirement.parse("*")


@dataclass(frozen=True)
class Package:
    key: str
    name: str
    source: str              # canonical source identity
    kind: str                # "native" | "luau"
    version: Version | None  # None for file: modules
    module: ModuleRelease
    release: Release | None  # None for file: modules
    spec_kind: str           # "forge" | "https" | "file"

    @property
    def label(self) -> str:
        return f"{self.name} {self.display_version}"

    @property
    def display_version(self) -> str:
        return str(self.version) if self.version is not None else "dev"

    @property
    def is_local(self) -> bool:
        return self.spec_kind == "file"


def package_key(name: str, version: Version | None, source: str) -> str:
    return f"{name} {version if version is not None else 'dev'} {source}"


@dataclass(frozen=True)
class Dep:
    name: str
    spec: specs.Specifier
    base_dir: str | None     # where a file: path is relative to: the requirer's own folder
    requirer: str            # ROOT or a package key
    requirer_label: str

    @property
    def requirement(self) -> Requirement:
        return self.spec.requirement or ANY

    @property
    def requirement_text(self) -> str:
        if self.spec.kind == "forge":
            return str(self.spec.requirement) if self.spec.requirement else "any version"
        return "the version at " + (self.spec.url or self.spec.raw)


@dataclass
class Resolution:
    packages: dict[str, Package]
    edges: dict[str, dict[str, str]]          # requirer key (or ROOT) -> name -> package key
    notes: list[str] = field(default_factory=list)

    def needed_by(self, key: str) -> list[str]:
        return sorted(r for r, deps in self.edges.items() if key in deps.values())

    def chain(self, key: str) -> list[str]:
        """One path from the project to ``key`` (which is in the tree): [ROOT, ..., key]. Shortest, then alphabetical."""
        from collections import deque

        parent: dict[str, str] = {}
        queue = deque([ROOT])
        while key not in parent:
            node = queue.popleft()
            for dep in sorted(self.edges.get(node, {}).values()):
                if dep not in parent and dep != ROOT:
                    parent[dep] = node
                    queue.append(dep)
        path = [key]
        while path[-1] != ROOT:
            path.append(parent[path[-1]])
        return list(reversed(path))


@dataclass
class _Failure:
    depth: int
    message: str
    fix: str | None = None


@dataclass
class _State:
    chosen: dict[tuple, Package]                       # slot -> package
    edges: dict[str, dict[str, str]]
    wants: dict[tuple[str, str], list[tuple[str, str]]]  # (source, name) -> [(requirer label, requirement text)]


class Solver:
    def __init__(
        self,
        network: Network,
        host: Host,
        locked: dict[tuple[str, str], set[Version]] | None = None,
        max_steps: int | None = None,
    ):
        self.network = network
        self.host = host
        self.locked = locked or {}
        self.max_steps = max_steps or int(network.env.get("NEOC_RESOLVE_LIMIT", "50000"))
        self.steps = 0
        self.notes: list[str] = []
        self._offers: dict[tuple[str, str], Offer] = {}
        self._releases: dict[str, list[Release]] = {}
        self._folders: dict[str, Release] = {}
        self._best: _Failure | None = None

    # --- reading sources ------------------------------------------------------------------------------------------

    def offer(self, dep: Dep, source: str) -> Offer:
        spec = dep.spec
        if spec.kind == "https":  # every edge that pins the folder is checked, not only the first one read
            if source not in self._folders:
                self._folders[source] = self.network.folder(source)
            release = self._folders[source]
            if spec.index_sha256 and release.index_sha256 != spec.index_sha256:
                raise IntegrityError(
                    f"{source} is not the release pinned by #sha256= (its neoc-release.json changed)",
                    fix="check with the publisher; update the #sha256= only if the change is expected",
                )
        cache_key = (source, dep.name)
        if cache_key in self._offers:
            return self._offers[cache_key]
        if spec.kind == "forge":
            if source not in self._releases:
                self._releases[source] = self.network.releases(source)
            offer = offer_from_releases(self._releases[source], dep.name)
        elif spec.kind == "https":
            offer = Offer(module_names=set(release.modules))
            module = release.modules.get(dep.name)
            if module is not None:
                offer.candidates.append(Candidate(module, release))
        else:
            directory = spec.absolute_path(dep.base_dir)
            if dep.name and not Path(directory).is_dir():
                raise SourceError(
                    f"{dep.name}'s folder {directory} does not exist or is not a folder (needed by {dep.requirer_label})",
                    fix=f"put it back, or change {dep.name} in the neoc.toml that names it",
                )
            offer = Offer(module_names=set(local_module_names(directory, self.host)))
            if dep.name in offer.module_names:
                offer.candidates.append(Candidate(local_module(directory, dep.name, self.host), None))  # type: ignore[arg-type]
        for note in offer.notes:
            if note not in self.notes:
                self.notes.append(note)
        self._offers[cache_key] = offer
        return offer

    def module_names(self, spec: specs.Specifier, base_dir: str | None) -> set[str]:
        """The module names a source offers: what ``neoc add`` chooses from when no name is given."""
        source = spec.source_id(base_dir)
        dep = Dep("", spec, base_dir, ROOT, "your project")
        if spec.kind == "forge":
            releases = self._releases.setdefault(source, self.network.releases(source))
            names: set[str] = set()
            for release in releases:
                if not release.problem:
                    names.update(release.modules)
            return names
        if spec.kind == "https":
            return set(self.network.folder(source).modules)
        del dep
        return set(local_module_names(spec.absolute_path(base_dir), self.host))

    # --- solving --------------------------------------------------------------------------------------------------

    def solve(self, root_deps: list[tuple[str, str]], root_dir: str) -> Resolution:
        queue: list[Dep] = []
        for name, text in root_deps:
            queue.append(Dep(name, specs.parse(text), root_dir, ROOT, "your project"))
        old_limit = sys.getrecursionlimit()
        sys.setrecursionlimit(max(old_limit, 20_000))
        try:
            state = self._search(_State({}, {ROOT: {}}, {}), tuple(queue))
        finally:
            sys.setrecursionlimit(old_limit)
        if state is None:
            assert self._best is not None
            raise ResolutionError(self._best.message, fix=self._best.fix)
        packages = {p.key: p for p in state.chosen.values()}
        return Resolution(packages, state.edges, list(self.notes))

    def _fail(self, state: _State, message: str, fix: str | None = None) -> None:
        # report the failure that got furthest; among equals the first, because later ones at the same depth are
        # usually the search backing away from it (trying older versions that cannot help)
        depth = len(state.chosen)
        if self._best is None or depth > self._best.depth:
            self._best = _Failure(depth, message, fix)

    def _search(self, state: _State, queue: tuple[Dep, ...]) -> _State | None:
        if not queue:  # a complete tree; a circle in it is a failed choice, so older versions get their turn
            circle = self._circle(state)
            if circle is not None:
                self._fail(state, circle, fix="a module cannot (indirectly) require itself; break the cycle in one of them")
                return None
            return state
        dep, rest = queue[0], queue[1:]
        self.steps += 1
        if self.steps > self.max_steps:
            raise ResolutionError(
                f"gave up after trying {self.max_steps} combinations: the version ranges in this tree conflict in too many ways",
                fix="narrow the ranges in neoc.toml, or update the modules with the oldest ranges",
            )
        requirer_pkg = next((p for p in state.chosen.values() if p.key == dep.requirer), None)
        if dep.spec.kind == "file" and requirer_pkg is not None and not requirer_pkg.is_local:
            raise ResolutionError(
                f"{requirer_pkg.label} ({requirer_pkg.source}) depends on {dep.name} = {dep.spec.raw!r}, a path on its author's machine",
                fix=f"ask the author of {requirer_pkg.source} to publish {dep.name} and depend on its release",
            )
        if requirer_pkg is not None and dep.name == requirer_pkg.name:
            raise ResolutionError(f"{requirer_pkg.label} ({requirer_pkg.source}) depends on itself")
        if dep.spec.kind == "https" and requirer_pkg is not None:
            note = f"{requirer_pkg.label} depends on {dep.name} at a fixed https: address; it cannot move with version ranges"
            if note not in self.notes:
                self.notes.append(note)

        source = dep.spec.source_id(dep.base_dir)
        wants = {k: list(v) for k, v in state.wants.items()}
        wants.setdefault((source, dep.name), []).append((dep.requirer_label, dep.requirement_text))

        # a name is one module: the same name from two sources cannot both be required
        for package in state.chosen.values():
            if package.name == dep.name and package.source != source:
                others = state.wants.get((package.source, package.name), [])
                lines = [f"    {source}  (needed by {dep.requirer_label})"]
                lines += [f"    {package.source}  (needed by {label})" for label, _ in others]
                self._fail(
                    state,
                    f"two different modules are called {dep.name}:\n" + "\n".join(lines),
                    fix=f"depend on one of them; a module's name is the name its code is required by, so two cannot share it",
                )
                return None

        offer = self.offer(dep, source)
        if not offer.module_names and offer.notes:
            notes = "".join(f"\n  {n}" for n in offer.notes)
            self._fail(
                state,
                f"{source} has no usable releases of {dep.name} (needed by {dep.requirer_label}){notes}",
                fix="publish a release with the neoc module release workflow",
            )
            return None
        if dep.name not in offer.module_names and not offer.candidates:
            have = ", ".join(sorted(offer.module_names)) or "no modules"
            self._fail(
                state,
                f"{source} has no module named {dep.name} (it has: {have})",
                fix="a dependency's name must be the name of the module it means: the name its code is required by",
            )
            return None

        ordered = self._ordered_candidates(dep, source, offer, state)
        if not ordered:
            self._fail(state, *self._no_candidate_message(dep, source, offer))
            return None

        for candidate in ordered:
            module = candidate.module
            version = module.version
            slot = (source, dep.name, compat_key(version) if (version is not None and dep.spec.kind == "forge") else "fixed")
            existing = state.chosen.get(slot)
            if existing is not None:
                if existing.version != version:
                    # the compatible slot is taken by a version this requirement does not accept
                    labels = wants[(source, dep.name)]
                    lines = "\n".join(f"    {label} needs {text}" for label, text in labels)
                    self._fail(
                        state,
                        f"{dep.name} ({source}) can't satisfy every requirement on {compat_label(slot[2]) if slot[2] != 'fixed' else 'it'} at once:\n{lines}\n"
                        f"  versions that are compatible with each other share one copy, and no one version fits all of these",
                        fix=self._slot_fix(dep, labels),
                    )
                    continue
                edges = {k: dict(v) for k, v in state.edges.items()}
                edges.setdefault(dep.requirer, {})[dep.name] = existing.key
                result = self._search(_State(state.chosen, edges, wants), rest)
                if result is not None:
                    return result
                continue
            package = Package(
                key=package_key(dep.name, version, source),
                name=dep.name,
                source=source,
                kind=module.kind,
                version=version,
                module=module,
                release=candidate.release,
                spec_kind=dep.spec.kind,
            )
            chosen = dict(state.chosen)
            chosen[slot] = package
            edges = {k: dict(v) for k, v in state.edges.items()}
            edges.setdefault(dep.requirer, {})[dep.name] = package.key
            edges.setdefault(package.key, {})
            base = module.local_dir if package.is_local else None
            children = []
            for child_name, child_text in module.dependencies:
                if not specs.is_identifier(child_name):
                    raise ResolutionError(f"{package.label} ({source}) declares a dependency called {child_name!r}, which is not a module name")
                try:
                    child_spec = specs.parse(child_text)
                except specs.SpecifierError as error:
                    raise ResolutionError(f"{package.label} ({source}) has a broken dependency {child_name} = {child_text!r}: {error.message}") from None
                children.append(Dep(child_name, child_spec, base, package.key, package.label))
            result = self._search(_State(chosen, edges, wants), rest + tuple(children))
            if result is not None:
                return result
        return None

    def _slot_fix(self, dep: Dep, labels: list[tuple[str, str]]) -> str:
        project = [text for label, text in labels if label == "your project"]
        if project:
            return f"change {dep.name}'s range in neoc.toml so it overlaps the others, or update the modules that pin it"
        return "update the modules that require it, so their ranges overlap"

    def _ordered_candidates(self, dep: Dep, source: str, offer: Offer, state: _State) -> list[Candidate]:
        req = dep.requirement
        locked = self.locked.get((source, dep.name), set())
        usable: list[Candidate] = []
        for candidate in offer.candidates:
            version = candidate.module.version
            if dep.spec.kind == "forge":
                assert version is not None
                if not req.matches(version):
                    continue
                if candidate.release.yanked and version not in locked:
                    continue
            if candidate.module.build_for(self.host) is None:
                continue
            usable.append(candidate)
        chosen_versions = {p.version for p in state.chosen.values() if p.source == source and p.name == dep.name}
        first = [c for c in usable if c.module.version in chosen_versions]
        second = [c for c in usable if c.module.version in locked and c not in first]
        third = [c for c in usable if c not in first and c not in second]
        return first + second + third

    def _no_candidate_message(self, dep: Dep, source: str, offer: Offer) -> tuple[str, str | None]:
        req = dep.requirement
        name = dep.name
        if dep.spec.kind != "forge":
            module = offer.candidates[0].module
            reason = module.why_no_build(self.host)
            return (f"{name} from {source} cannot be used here: {reason}", self._build_fix(module))
        in_range = [c for c in offer.candidates if req.matches(c.version)]
        available = ", ".join(str(c.version) for c in offer.candidates[:6]) or "none"
        needed = f"(needed by {dep.requirer_label})"
        if not offer.candidates:
            notes = "".join(f"\n  {n}" for n in offer.notes)
            return (f"{source} has no usable releases of {name} {needed}{notes}", "publish a release with the neoc module release workflow")
        if not in_range:
            return (f"no version of {name} matches {req} {needed}; available: {available}", f"use a range that includes one of them, such as #^{offer.candidates[0].version}")
        lines = []
        for c in in_range[:4]:
            if c.release.yanked:
                lines.append(f"  {c.version} was yanked")
            elif c.module.build_for(self.host) is None:
                lines.append(f"  {c.version}: {c.module.why_no_build(self.host)}")
        newest = in_range[0]
        return (f"no version of {name} matching {req} can be used on this machine {needed}:\n" + "\n".join(lines), self._build_fix(newest.module))

    def _build_fix(self, module: ModuleRelease) -> str:
        if any(b.target == self.host.target for b in module.builds) or module.kind == "luau":
            return f"wait for a release built for neoc {self.host.neoc}, or use the neoc it was built for"
        return f"ask its author to build it for {self.host.target}"

    def _circle(self, state: _State) -> str | None:
        """The first circle in a complete tree, as an error message, or None."""
        labels = {p.key: p.label for p in state.chosen.values()}
        graph = {k: set(v.values()) for k, v in state.edges.items() if k != ROOT}
        visiting: list[str] = []
        done: set[str] = set()

        def visit(node: str) -> str | None:
            if node in visiting:
                cycle = visiting[visiting.index(node):] + [node]
                return "modules depend on each other in a circle: " + " → ".join(labels[k] for k in cycle)
            if node in done:
                return None
            visiting.append(node)
            found = next((c for c in (visit(child) for child in sorted(graph.get(node, ()))) if c), None)
            visiting.pop()
            done.add(node)
            return found

        return next((c for c in (visit(node) for node in sorted(graph)) if c), None)

__all__ = ["Solver", "Resolution", "Package", "Dep", "ROOT", "package_key", "SourceError"]
