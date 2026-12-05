"""What a source publishes: releases, the modules in them, and each module's builds.

A release is found by its tag:

- ``v1.4.2`` is a release of every module it contains, all at 1.4.2 (one module per repository, or a monorepo that
  versions its modules together);
- ``simd_json-v1.4.2`` is a release of the module ``simd_json`` alone (a monorepo that versions modules separately).

Any other tag is not a release of a module and is ignored. A release without its ``neoc-release.json`` index (made
before the release workflow wrote one, or by hand) is skipped with a note, never guessed at.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .errors import VersionError
from .semver import Version

def library_ext(target: str) -> str:
    """The file extension of a native module on a platform: Linux and macOS are the platforms neoc loads them on."""
    return "dylib" if "apple" in target else "so"


@dataclass(frozen=True)
class Host:
    """The neoc that is resolving: its version, the ABI its native modules must be built for, and its platform."""

    neoc: str
    abi: str
    target: str


@dataclass(frozen=True)
class Build:
    target: str            # a Rust target triple, or "any" for a Luau module
    abi: str | None        # native only: the module ABI string the library carries
    file: str              # file name in the release
    sha256: str


@dataclass(frozen=True)
class ModuleRelease:
    name: str
    kind: str                                   # "native" | "luau"
    version: Version | None                     # None: a local (file:) module, which has no version
    dependencies: tuple[tuple[str, str], ...]   # (name, specifier text), in the order declared
    builds: tuple[Build, ...]
    luau_files: tuple[str, ...] = ()            # a Luau module's files, relative to its root ("init.luau", "util.luau")
    local_dir: str | None = None                # file: modules: where it is on disk

    def build_for(self, host: Host) -> Build | None:
        if self.kind == "luau":
            return next((b for b in self.builds if b.target == "any"), None)
        return next((b for b in self.builds if b.target == host.target and b.abi == host.abi), None)

    def why_no_build(self, host: Host) -> str:
        """Why ``build_for`` found nothing, for an error message."""
        same_target = [b for b in self.builds if b.target == host.target]
        if not same_target:
            targets = ", ".join(sorted({b.target for b in self.builds})) or "none"
            return f"it has no build for {host.target} (it has: {targets})"
        if all(b.abi is None for b in same_target):
            return "it is not a neoc module (its library carries no module ABI)"
        return "it was built for another neoc (its module ABI differs from this neoc's)"

    @property
    def display_version(self) -> str:
        return str(self.version) if self.version is not None else "dev"


@dataclass(frozen=True)
class Release:
    tag: str
    version: Version | None
    modules: dict[str, ModuleRelease]
    yanked: bool = False
    commit: str = ""
    index_sha256: str = ""
    problem: str | None = None   # set when the release cannot be used; the reason is shown, never guessed past


_TAG_RE = re.compile(r"^(?:(?P<module>[A-Za-z_][A-Za-z0-9_]*)-)?v(?P<version>.+)$")


def classify_tag(tag: str) -> tuple[str | None, Version] | None:
    """``(module or None, version)`` for a release tag, or None for a tag that is not a module release."""
    match = _TAG_RE.match(tag)
    if not match:
        return None
    try:
        return match["module"], Version.parse(match["version"])
    except VersionError:
        return None


@dataclass
class Candidate:
    """One version of one module that a source offers, with the release it came from."""

    module: ModuleRelease
    release: Release

    @property
    def version(self) -> Version:
        assert self.module.version is not None
        return self.module.version


@dataclass
class Offer:
    """Everything one source offers for one module name, and the notes on releases that had to be skipped."""

    candidates: list[Candidate] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    module_names: set[str] = field(default_factory=set)


def offer_from_releases(releases: list[Release], name: str) -> Offer:
    """The versions of module ``name`` across a source's releases, newest first.

    Rules (each is a scenario in features/publish.feature):
    - a ``v*`` release offers every module it contains, at the release's version; a module whose own version differs
      from the tag is a broken release, skipped with a note;
    - a ``<name>-v*`` release offers only that module;
    - the same module and version from both kinds of tag is ambiguous: both are skipped with a note;
    - a release with a problem (no index) is skipped with a note.
    """
    offer = Offer()
    seen: dict[Version, list[Candidate]] = {}
    for release in releases:
        classified = classify_tag(release.tag)
        if classified is None:
            continue
        tag_module, tag_version = classified
        if release.problem:
            offer.notes.append(f"skipped release {release.tag}: {release.problem}")
            continue
        offer.module_names.update(release.modules)
        if tag_module is not None and set(release.modules) != {tag_module}:
            offer.notes.append(f"skipped release {release.tag}: its tag names {tag_module} but it contains {', '.join(sorted(release.modules)) or 'nothing'}")
            continue
        module = release.modules.get(name)
        if module is None:
            continue
        if module.version != tag_version:
            offer.notes.append(f"skipped release {release.tag}: it says {name} is {module.display_version}, not {tag_version}")
            continue
        seen.setdefault(tag_version, []).append(Candidate(module, release))
    for version, found in seen.items():
        if len(found) > 1:
            tags = ", ".join(sorted(c.release.tag for c in found))
            offer.notes.append(f"skipped {name} {version}: it is published by more than one release ({tags})")
            continue
        offer.candidates.append(found[0])
    offer.candidates.sort(key=lambda c: c.version, reverse=True)
    return offer
