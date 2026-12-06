"""The global store: one copy of every module build, keyed by the checksum of what was downloaded.

    $NEOC_HOME/store/<sha256>/neoc-simd_json.dylib     a native module
    $NEOC_HOME/store/<sha256>/init.luau, util.luau     a Luau module

Nothing is ever installed into a project. Two projects that use the same build share one folder; a build reached
through a mirror and through its origin is one folder, because the key is the content. A folder is complete or
absent (it is written under a temporary name of its own and renamed), so an interrupted fetch never leaves half a
module, and several processes fetching the same build at once share one copy.

``file:`` modules are not copied: they are used where they are, which is what makes them live.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import safepath
from .errors import IntegrityError
from .index import Host, library_ext
from .lock import Lock, LockedBuild, LockedPackage, moved_message
from .network import Network, sha256
from .specifier import mask


@dataclass(frozen=True)
class Installed:
    root: Path                # where the module's files are: a store folder, or a file: module's own folder
    library: Path | None      # a native module's library


class Store:
    def __init__(self, home: Path):
        self.home = home
        self.root = home / "store"

    def folder(self, sha: str) -> Path:
        return self.root / sha

    def has(self, sha: str) -> bool:
        return (self.folder(sha) / ".complete").is_file()

    def install(self, package: LockedPackage, build: LockedBuild, network: Network, target: str, fetched: list[str]) -> Installed:
        if package.is_local:
            root = Path(package.path)
            return Installed(root, Path(build.file) if package.kind == "native" else None)
        folder = self.folder(build.sha256)
        if not self.has(build.sha256):
            now = network.current_commit(package.source, package.tag)
            if package.commit and now and now != package.commit:
                raise IntegrityError(
                    moved_message(package.source, package.tag, now, package.commit),
                    fix=f"if the move is expected, run `neoc update {package.name}`; otherwise ask the publisher why the tag moved",
                )
            data, place = network.download(package.source, package.tag, package.name, package.version, build.target, build.abi)
            got = sha256(data)
            if got != build.sha256:
                now = network.current_sha(package.source, package.tag, package.name, build.target, build.abi)
                if now == got:
                    raise IntegrityError(
                        f"{package.label}'s files in release {package.tag} of {package.source} were replaced after neoc.lock was written",
                        fix=f"if the new files are expected, run `neoc update {package.name}`; otherwise ask the publisher why the release changed",
                    )
                raise IntegrityError(
                    f"the {build.target} build of {package.label} from {mask(place)} does not match neoc.lock (sha256 {got[:12]}…, expected {build.sha256[:12]}…)",
                    fix="nothing was installed; check the mirror or the network, then try again",
                )
            self._write(folder, package, data, target)
            fetched.append(f"{package.label}")
        lib = folder / f"neoc-{package.name}.{library_ext(target)}" if package.kind == "native" else None
        return Installed(folder, lib)

    def _write(self, folder: Path, package: LockedPackage, data: bytes, target: str) -> None:
        """Write a build under a staging name of its own, then publish it whole. Several neoc processes can write the
        same build at once: the first to publish wins and the others discard their copy, which is the same bytes."""
        self.root.mkdir(parents=True, exist_ok=True)
        temp = safepath.ordinary(Path(tempfile.mkdtemp(dir=self.root, prefix=folder.name + ".partial-")))
        try:
            if package.kind == "native":
                (temp / f"neoc-{package.name}.{library_ext(target)}").write_bytes(data)
            else:
                for file in package.luau_entries:
                    path = safepath.inside(temp, file)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(f"-- {package.name} {package.version}: {file}\n")
            (temp / ".complete").write_text(package.key + "\n")
            while not self.has(folder.name):
                try:
                    os.rename(temp, folder)
                except OSError:
                    if not self.has(folder.name):  # what is there was left half-written: move it out of the way
                        self._discard(folder)
        finally:
            shutil.rmtree(temp, ignore_errors=True)

    def _discard(self, folder: Path) -> None:
        aside = Path(tempfile.mkdtemp(dir=self.root, prefix=folder.name + ".broken-"))
        with contextlib.suppress(FileNotFoundError):
            os.rename(folder, aside / folder.name)
        shutil.rmtree(aside)


def install_all(lock: Lock, store: Store, network: Network, host: Host) -> tuple[dict[str, Installed], list[str]]:
    """Make every module in the lock available on this machine. Returns where each is, and what had to be fetched."""
    from .errors import LockError

    installed: dict[str, Installed] = {}
    fetched: list[str] = []
    for key, package in lock.packages.items():
        build = package.build_for(host)
        if build is None:
            targets = ", ".join(sorted(b.target for b in package.builds)) or "none"
            raise LockError(
                f"{package.label} ({package.source}) has no build for {host.target} in neoc.lock (it has: {targets})",
                fix=f"ask its author to build it for {host.target}, or run this project on one of those platforms",
            )
        installed[key] = store.install(package, build, network, host.target, fetched)
    return installed, fetched
