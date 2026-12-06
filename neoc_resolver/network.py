"""Reaching sources: forges' Releases, https folders, local file: modules, through mirrors, with tokens.

The reference implementation never touches the real network. A *world* file (``NEOC_WORLD``, JSON) describes what
each remote source publishes, and this module serves it exactly as a forge or a CDN would: private repositories
answer "not found" without the right token, a mirror can lack a source or serve different bytes, and an asset can be
replaced after it was published. That file is the test seam: in the Rust port the same scenarios point neoc at a
local server instead (see README.md, "Porting the spec to cucumber-rs").

``file:`` modules are read from the real disk, as neoc would.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from . import safepath
from .errors import SourceError, SpecifierError, VersionError
from .index import Build, Host, ModuleRelease, Release, library_ext
from .semver import Version

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11
    import tomli as tomllib  # type: ignore[no-redef]

ABI_RE = re.compile(rb"neoc-module/\d+ luau/[^\s\x00]+ mlua/[^\s\x00]+")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def tree_sha256(root: Path, files: tuple[str, ...]) -> str:
    """The checksum of a folder of files: each file's name and length go in with its bytes, so two folders match only
    when they hold the same files with the same contents."""
    digest = hashlib.sha256()
    for name in files:
        data = (root / name).read_bytes()
        digest.update(f"{name}\0{len(data)}\0".encode())
        digest.update(data)
    return digest.hexdigest()


def host_of(source_id: str) -> str:
    if source_id.startswith("github:"):
        return "github.com"
    if source_id.startswith("gitlab:"):
        return "gitlab.com"
    return source_id.split("://", 1)[1].split("/", 1)[0]


def token_variable(host: str) -> str:
    return "NEOC_TOKEN_" + re.sub(r"[^A-Za-z0-9]", "_", host).upper()


@dataclass(frozen=True)
class Mirror:
    prefix: str   # a canonical source identity, or its leading part ("github:flying-dice")
    url: str      # https://… base the mirror serves from

    def covers(self, source_id: str) -> bool:
        if self.prefix.endswith("/"):
            return source_id.startswith(self.prefix)
        return source_id == self.prefix or source_id.startswith(self.prefix + "/")


def parse_mirrors(table: dict, where: str) -> list[Mirror]:
    from . import specifier

    mirrors = []
    for prefix, url in table.items():
        if not isinstance(url, str) or not url.startswith("https://"):
            raise SpecifierError(f"{where}: the mirror for {specifier.mask(prefix)!r} must be an https:// address")
        if prefix.startswith("file:"):
            raise SpecifierError(f"{where}: file: sources are local and cannot be mirrored")
        canonical = prefix
        if re.fullmatch(r"(github|gitlab):[^/#]+", prefix):
            canonical = prefix.lower()  # an owner or group: every repository under it
        else:
            try:
                canonical = specifier.parse(prefix).source_id()
            except SpecifierError as error:
                raise SpecifierError(f"{where}: mirror prefix {error.message}") from None
        mirrors.append(Mirror(canonical, url.rstrip("/") + "/"))
    return mirrors


def choose_mirror(mirrors: list[Mirror], source_id: str) -> Mirror | None:
    """The mirror for a source: the one with the longest matching prefix; the earlier one (the project's) on a tie."""
    best: Mirror | None = None
    for mirror in mirrors:
        if mirror.covers(source_id) and (best is None or len(mirror.prefix) > len(best.prefix)):
            best = mirror
    return best


class Network:
    def __init__(self, world: dict, mirrors: list[Mirror], env: dict[str, str]):
        self.world = world
        self.mirrors = mirrors
        self.env = env
        self.log_file = env.get("NEOC_LOG")  # test seam: every read and download is appended here

    # --- what a host publishes ------------------------------------------------------------------------------------

    def abi_of(self, neoc: str) -> str:
        abis = self.world.get("abis", {})
        return abis.get(neoc, f"neoc-module/1 luau/0.705 mlua/0.12.2+neoc{neoc}")

    def _source(self, source_id: str) -> tuple[dict, str]:
        from .specifier import mask

        mirror = choose_mirror(self.mirrors, source_id)
        place = mirror.url if mirror else host_of(source_id)
        entry = self.world.get("sources", {}).get(source_id)
        if mirror:
            served = self.world.get("mirrors", {}).get(mirror.url, {})
            if mirror.url not in self.world.get("mirrors", {}) or source_id in served.get("missing", []) or entry is None:
                raise SourceError(
                    f"the mirror {mask(mirror.url)} has no copy of {source_id}",
                    fix=f"add it to the mirror, or remove the mirror for {mirror.prefix}",
                )
            return entry, mirror.url
        if entry is None or entry.get("deleted"):
            raise SourceError(f"{source_id} does not exist, or is private", fix=self._auth_fix(source_id))
        if entry.get("unreachable"):
            raise SourceError(f"cannot reach {host_of(source_id)} to read {source_id}", fix="check the network, or configure a mirror")
        if entry.get("private"):
            token = self.env.get(token_variable(host_of(source_id)))
            if token is None:
                raise SourceError(f"{source_id} does not exist, or is private", fix=self._auth_fix(source_id))
            if token != entry.get("token"):
                raise SourceError(f"{host_of(source_id)} refused the token in {token_variable(host_of(source_id))}", fix="check the token's access to this repository")
        return entry, place

    def _auth_fix(self, source_id: str) -> str:
        host = host_of(source_id)
        if source_id.startswith(("github:", "github+")):
            return f"check the name; if it is private, sign in with `gh auth login` or set {token_variable(host)}"
        return f"check the address; if it is private, set {token_variable(host)}"

    def _log(self, line: str) -> None:
        if self.log_file:
            with open(self.log_file, "a") as f:
                f.write(line + "\n")

    def releases(self, source_id: str) -> list[Release]:
        entry, place = self._source(source_id)
        self._log(f"read {source_id} via {place}")
        tampered = self._tampered(source_id, place)
        return [self._release(source_id, r, tampered) for r in entry.get("releases", [])]

    def folder(self, url: str) -> Release:
        entry, place = self._source(url)
        self._log(f"read {url} via {place}")
        return self._release(url, entry["release"], self._tampered(url, place))

    def _tampered(self, source_id: str, place: str) -> bool:
        return source_id in self.world.get("mirrors", {}).get(place, {}).get("tamper", [])

    def _release(self, source_id: str, data: dict, tampered: bool) -> Release:
        tag = data.get("tag", "")
        modules: dict[str, ModuleRelease] = {}
        problem = "it has no neoc-release.json" if data.get("no_index") else None
        for m in data.get("modules", []):
            if not safepath.is_module_name(m["name"]):
                problem = f"its neoc-release.json names a module {m['name']!r}, which is not a module name"
                continue
            outside = next((f for f in m.get("files", []) if not safepath.is_relative_file(f)), None)
            if outside is not None:
                problem = f"its neoc-release.json lists the file {outside!r} for {m['name']}, which is not a path inside the module"
                continue
            try:
                version = Version.parse(m["version"])
            except VersionError as error:
                problem = f"its neoc-release.json gives {m['name']} the version {m['version']!r}: {error.message}"
                continue
            builds = []
            for target in m.get("targets", ["any"] if m.get("kind") == "luau" else []):
                for neoc in m.get("neoc", ["0.2.0"]) if m.get("kind", "native") == "native" else [None]:
                    abi = self.abi_of(neoc) if neoc else None
                    content = self.artifact_bytes(source_id, m["name"], str(version), target, abi, data, tampered=False)
                    file = (
                        f"neoc-{m['name']}-{version}-neoc{neoc}-{target}.tar.gz"
                        if neoc
                        else f"neoc-{m['name']}-{version}-luau.tar.gz"
                    )
                    builds.append(Build(target, abi, file, sha256(content)))
            modules[m["name"]] = ModuleRelease(
                name=m["name"],
                kind=m.get("kind", "native"),
                version=version,
                dependencies=tuple(m.get("dependencies", {}).items()),
                builds=tuple(builds),
                luau_files=tuple(m.get("files", ["init.luau"] if m.get("kind") == "luau" else [])),
            )
        index_sha = sha256(json.dumps(data, sort_keys=True).encode())
        version = None
        from .index import classify_tag

        classified = classify_tag(tag)
        if classified:
            version = classified[1]
        del tampered  # a mirror that alters files is caught when they are downloaded and checked
        return Release(tag, version, modules, bool(data.get("yanked")), data.get("commit", ""), index_sha, problem)

    def artifact_bytes(self, source_id, name, version, target, abi, release_data, tampered) -> bytes:
        text = f"neoc module {name} {version} for {target} from {source_id}\n"
        if abi:
            text += abi + "\n"
        if release_data.get("replaced"):
            text += "rebuilt after publishing\n"
        if tampered:
            text += "altered by the mirror\n"
        return text.encode()

    def download(self, source_id: str, tag: str, name: str, version: str, target: str, abi: str | None) -> tuple[bytes, str]:
        """The bytes of one build and the place that served them (the source's host, or its mirror)."""
        entry, place = self._source(source_id)
        data = next((r for r in entry.get("releases", [entry.get("release")]) if r and r.get("tag") == tag), None)
        if data is None:
            raise SourceError(
                f"{source_id} no longer has release {tag}, and {name} {version} is not in the store",
                fix=f"restore the release, or run `neoc update {name}` to choose another version",
            )
        self._log(f"download {name} {version} {target} via {place}")
        return self.artifact_bytes(source_id, name, version, target, abi, data, tampered=self._tampered(source_id, place)), place

    def current_commit(self, source_id: str, tag: str) -> str:
        """The commit a release's tag points at today, or "" when the source has no such release (or records no commit)."""
        entry, _ = self._source(source_id)
        data = next((r for r in entry.get("releases", [entry.get("release")]) if r and r.get("tag") == tag), {})
        return data.get("commit", "")

    def current_sha(self, source_id: str, tag: str, name: str, target: str, abi: str | None) -> str:
        """What the source's index says a build's checksum is today (to tell a replaced release from a damaged download)."""
        entry, _ = self._source(source_id)
        data = next(r for r in entry.get("releases", [entry.get("release")]) if r and r.get("tag") == tag)
        module = next(m for m in data.get("modules", []) if m["name"] == name)
        return sha256(self.artifact_bytes(source_id, name, module["version"], target, abi, data, tampered=False))


# --- file: modules ------------------------------------------------------------------------------------------------


def _read_toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text())
    except (tomllib.TOMLDecodeError, *safepath.UNREADABLE) as error:
        raise SourceError(f"{path} is not valid TOML: {safepath.why_unreadable(error)}") from None


def _sources(value: object) -> bool:
    """Whether ``value`` is a table of dependency names to sources, all text."""
    return isinstance(value, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in value.items())


def _project_of(root: Path) -> dict:
    """A local module's neoc.toml (empty when there is none), refused with a reason when it is not what neoc reads."""
    path = root / "neoc.toml"
    data = _read_toml(path) if path.is_file() else {}
    module = data.get("module", {})
    checks = [
        (not isinstance(module, dict), "[module] is not a table"),
        (isinstance(module, dict) and not isinstance(module.get("name", ""), str), "its module name is not text"),
        (not _sources(data.get("dependencies", {})), "[dependencies] is not a table of names to sources"),
    ]
    problem = next((message for failed, message in checks if failed), None)
    if problem:
        raise SourceError(f"{path} is damaged: {problem}")
    return data


def _manifest_of(root: Path) -> dict | None:
    """An unpacked release archive's manifest.json, or None; refused with a reason when it is not what neoc reads."""
    path = root / "manifest.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, *safepath.UNREADABLE) as error:
        raise SourceError(f"{path} is not valid JSON: {safepath.why_unreadable(error)}") from None
    fields = data if isinstance(data, dict) else {}
    checks = [
        (not isinstance(data, dict), "it is not a JSON object"),
        (not isinstance(fields.get("name"), str), "it has no name"),
        (not safepath.is_relative_file(fields.get("library")), f"its library {fields.get('library')!r} is not a file in its folder"),
        (not isinstance(fields.get("version", ""), str), "its version is not text"),
        (not isinstance(fields.get("target", ""), str), "its target is not text"),
        (not _sources(fields.get("dependencies", {})), "its dependencies are not a table of names to sources"),
    ]
    problem = next((message for failed, message in checks if failed), None)
    if problem:
        raise SourceError(f"{path} is damaged: {problem}", fix="unpack the release archive again")
    return data


def local_module_names(directory: str, host: Host) -> list[str]:
    """The modules a local directory offers (usually one)."""
    root = Path(directory)
    if not root.is_dir():
        raise SourceError(f"{directory} does not exist or is not a folder")
    manifest = _manifest_of(root)
    if manifest is not None:
        names = [manifest["name"]]
    else:
        names = sorted({_library_name(p.name, host) for p in root.iterdir() if _library_name(p.name, host)})
    if manifest is None and (root / "init.luau").is_file():
        name = _project_of(root).get("module", {}).get("name")
        if not name:
            raise SourceError(f"{directory} is a Luau module without a name", fix="add [module] name = \"…\" to its neoc.toml")
        names.append(name)
    bad = next((n for n in names if not safepath.is_module_name(n)), None)
    if bad is not None:
        raise SourceError(f"{directory} names its module {bad!r}, which is not a module name", fix="name it as its code is required, such as tools")
    return names


def _library_name(file_name: str, host: Host) -> str | None:
    ext = library_ext(host.target)
    match = re.fullmatch(rf"(?:neoc-|lib)?([A-Za-z_][A-Za-z0-9_]*)\.{ext}", file_name)
    return match[1] if match else None


def local_library(directory: str, name: str, host: Host) -> Path | None:
    """The library ``local_module`` would load for ``name`` from ``directory`` now, if there is one."""
    root = Path(directory)
    manifest = _manifest_of(root)
    if manifest is not None:
        library = root / manifest["library"]
        return library if library.is_file() else None
    return next((p for p in sorted(root.iterdir()) if _library_name(p.name, host) == name), None)


def local_dependencies(directory: str) -> dict[str, str]:
    """What the local module in ``directory`` says it needs, read the way ``local_module`` reads it."""
    root = Path(directory)
    declared = dict(_project_of(root).get("dependencies", {}))
    manifest = _manifest_of(root)
    if manifest is not None:
        return dict(manifest.get("dependencies", {})) or declared
    return declared


def local_module(directory: str, name: str, host: Host) -> ModuleRelease:
    """Read the local module ``name`` from ``directory``: an unpacked release archive, a build folder, or a Luau module."""
    root = Path(directory)
    project = _project_of(root)
    deps = tuple((k, v) for k, v in project.get("dependencies", {}).items())
    data = _manifest_of(root)
    if data is not None:
        library = root / data["library"]
        if not library.is_file():
            raise SourceError(f"{root / 'manifest.json'} names the library {data['library']}, which is not in its folder", fix="unpack the release archive again")
        content = library.read_bytes()
        return ModuleRelease(
            name, "native", Version.parse(data["version"]) if data.get("version") else None,
            tuple(data.get("dependencies", {}).items()) or deps,
            (Build(data.get("target", host.target), _abi_in(content), str(library), sha256(content)),),
            local_dir=str(root),
        )
    if (root / "init.luau").is_file() and project.get("module", {}).get("name") == name:
        files = _luau_files(root)
        return ModuleRelease(name, "luau", None, deps, (Build("any", None, str(root), tree_sha256(root, files)),), files, str(root))
    ext = library_ext(host.target)
    matches = [p for p in root.iterdir() if _library_name(p.name, host) == name]
    if len(matches) > 1:
        listed = ", ".join(sorted(p.name for p in matches))
        raise SourceError(f"{directory} has more than one library for {name} ({listed})", fix=f"keep one of them, such as neoc-{name}.{ext}")
    library = matches[0]
    if not library.is_file():  # a folder, or a link to a device that would be read without end
        raise SourceError(f"{library} is not a file neoc can read", fix="put the built library itself there")
    content = library.read_bytes()
    return ModuleRelease(name, "native", None, deps, (Build(host.target, _abi_in(content), str(library), sha256(content)),), local_dir=str(root))


def _luau_files(root: Path) -> tuple[str, ...]:
    """A local Luau module's files, as neoc copies them. A link (to a file or a folder) is refused rather than
    followed out of the module, and so is a name neoc cannot store everywhere; a folder named like the store's mark
    of a finished folder (``.complete``) is left out."""
    files = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if any(part.lower() == ".complete" for part in rel.split("/")):
            continue
        if path.is_symlink() and (path.suffix == ".luau" or path.is_dir()):
            raise SourceError(f"{path} is a link; neoc copies a local module's own files, never what a link points to", fix="replace the link with the file or folder itself")
        if path.suffix == ".luau" and path.is_file():
            if not safepath.is_relative_file(rel):
                raise SourceError(f"{path} has a name neoc cannot store on every system", fix="rename it without ':' or '\\'")
            files.append(rel)
    return tuple(files)


def _abi_in(content: bytes) -> str | None:
    """The module ABI string a library carries, read from its bytes as neoc does (it never opens the library to ask)."""
    match = ABI_RE.search(content)
    return match.group(0).decode() if match else None


def load_world(env: dict[str, str]) -> dict:
    """What remote sources publish (the test seam). Without NEOC_WORLD, no remote source exists."""
    path = env.get("NEOC_WORLD")
    return json.loads(Path(path).read_text()) if path else {}
