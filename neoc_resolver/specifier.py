"""Dependency specifiers: the full URI a user writes, parsed, validated and reduced to a canonical source identity.

Six forms, and nothing else (a closed list: a typo is an error, never a new scheme):

    github:owner/repo[#range]                     github.com Releases
    gitlab:group[/subgroup...]/project[#range]    gitlab.com Releases
    github+https://host/owner/repo[#range]        GitHub Enterprise Releases
    gitlab+https://host/group/.../project[#range] self-hosted GitLab Releases
    https://host/path/to/folder/[#sha256=HEX]     a folder of release files (CDN, server); one fixed version
    file:relative/or/absolute  |  file:///abs     a local module, live

The *identity* of a source (``source_id``) is what the lockfile, the store and permission grants are keyed by. Two
spellings of one place have one identity: ``https://github.com/Acme/Json.git`` is ``github:acme/json``.

Which module of a source is meant is never part of the specifier: it is the dependency's name (the key in
``[dependencies]``), which is also the name the module exports (``luaopen_<name>``) and the name you ``require``.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from .errors import RequirementError, SpecifierError
from .semver import Requirement

FORGE_HOSTS = {"github": "github.com", "gitlab": "gitlab.com"}

_GH_OWNER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_SEGMENT = re.compile(r"^[A-Za-z0-9._-]+$")
_HOST = re.compile(r"^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*(?::\d{1,5})?$")
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SUPPORTED = "github:owner/repo, gitlab:group/project, github+https://host/owner/repo, gitlab+https://host/group/project, https://host/folder/ or file:path"


@dataclass(frozen=True)
class Specifier:
    kind: str                         # "forge" | "https" | "file"
    raw: str                          # exactly what was written
    forge: str | None = None          # "github" | "gitlab"
    host: str | None = None           # forge or https host, lowercase
    path: tuple[str, ...] = ()        # forge project path, canonical (lowercase)
    url: str | None = None            # https folder, canonical, ends in "/"
    file_path: str | None = None      # file: path as written (posix)
    requirement: Requirement | None = None
    index_sha256: str | None = None   # https only: pins the folder's release index

    # --- identity -------------------------------------------------------------------------------------------------

    def source_id(self, base_dir: str | None = None) -> str:
        """The canonical identity. A ``file:`` source needs the directory its path is relative to."""
        if self.kind == "forge":
            assert self.forge and self.host
            if self.host == FORGE_HOSTS[self.forge]:
                return f"{self.forge}:{'/'.join(self.path)}"
            return f"{self.forge}+https://{self.host}/{'/'.join(self.path)}"
        if self.kind == "https":
            assert self.url
            return self.url
        return "file://" + self.absolute_path(base_dir)

    def absolute_path(self, base_dir: str | None) -> str:
        assert self.kind == "file" and self.file_path is not None
        assert base_dir is not None or posixpath.isabs(self.file_path)
        return posixpath.normpath(posixpath.join(base_dir or "/", self.file_path))

    def with_requirement(self, requirement: Requirement) -> "Specifier":
        assert self.kind == "forge"
        return Specifier(**{**self.__dict__, "requirement": requirement})

    def manifest_text(self) -> str:
        """How this dependency is written into neoc.toml: canonical source, the range kept as the user wrote it."""
        if self.kind == "forge":
            base = self.source_id()
            return f"{base}#{self.requirement}" if self.requirement is not None else base
        if self.kind == "https":
            return f"{self.url}#sha256={self.index_sha256}" if self.index_sha256 else str(self.url)
        return f"file:{self.file_path}"


# --- parsing ------------------------------------------------------------------------------------------------------


def _forge_path(forge: str, host: str, path: str, raw: str) -> tuple[str, ...]:
    segments = [s for s in path.split("/")]
    if segments and segments[-1] == "":
        segments = segments[:-1]  # one trailing slash is harmless
    if any(s == "" for s in segments):
        raise SpecifierError(f"{raw!r} has an empty path segment")
    if segments and segments[-1].lower().endswith(".git"):
        segments[-1] = segments[-1][:-4]
    for s in segments:
        if s in (".", "..") or not _SEGMENT.match(s):
            raise SpecifierError(f"{raw!r}: {s!r} is not a valid {forge} path segment")
    if forge == "github":
        if len(segments) != 2:
            hint = (
                "a release's modules are chosen by the dependency's name, not by a path"
                if len(segments) > 2
                else "a GitHub repository is owner/repo"
            )
            raise SpecifierError(f"{raw!r}: expected owner/repo after {forge}:, got {len(segments)} segment(s); {hint}")
        if not _GH_OWNER.match(segments[0]):
            raise SpecifierError(f"{raw!r}: {segments[0]!r} is not a GitHub user or organisation name")
    else:
        if len(segments) < 2:
            raise SpecifierError(f"{raw!r}: expected group/project after {forge}:")
        if "-" in segments:
            raise SpecifierError(
                f"{raw!r} contains '/-/', which GitLab uses for pages inside a project, not for a project",
                fix=f"use the project's own address: {forge}:{'/'.join(segments[: segments.index('-')])}",
            )
    return tuple(s.lower() for s in segments)


def _requirement_fragment(fragment: str, raw: str) -> Requirement:
    if fragment == "":
        raise SpecifierError(f"{raw!r} ends in '#' with no version range", fix="remove the '#', or add a range such as #^1.2")
    if fragment.startswith("sha256="):
        raise SpecifierError(
            f"{raw!r}: a #sha256= pin is for https: folders; a release source is pinned by neoc.lock",
            fix="remove the #sha256= part",
        )
    if re.fullmatch(r"[vV]\d+\.\d+\.\d+.*", fragment):
        raise SpecifierError(
            f"{raw!r}: {fragment!r} is a tag, but the part after '#' is a version range",
            fix=f"write #={fragment[1:]} for exactly that version, or #^{fragment[1:]} for it and later compatible ones",
        )
    if re.fullmatch(r"[A-Za-z][\w./-]*", fragment) and not re.fullmatch(r"[xX*]", fragment):
        raise SpecifierError(
            f"{raw!r}: {fragment!r} looks like a branch or ref; modules come from releases, chosen by version range",
            fix="use a range such as #^1.2, or no '#' for the newest release",
        )
    return Requirement.parse(fragment)


def _reject_unsupported(text: str) -> None:
    lowered = text.lower()
    if lowered.startswith("http://") or lowered.startswith("github+http://") or lowered.startswith("gitlab+http://"):
        raise SpecifierError(f"{text!r} uses http://; native code is only fetched over https", fix="use https://")
    for prefix in ("git+", "git://", "ssh://", "git@"):
        if lowered.startswith(prefix):
            raise SpecifierError(
                f"{text!r} is a git source; modules are installed from releases (prebuilt), never from git checkouts",
                fix="use github:owner/repo or gitlab:group/project, which read the repository's Releases",
            )
    for forge in FORGE_HOSTS:
        if lowered.startswith(f"{forge}://"):
            raise SpecifierError(f"{text!r} has '//' after {forge}:", fix=f"write {forge}:{text.split('://', 1)[1]}")


_KNOWN_PREFIX = re.compile(r"\s*(?:(?:https?|github\+https?|gitlab\+https?|git\+[a-z]+|git|ssh)://|(?:github|gitlab):|git@)", re.I)


def mask(text: str) -> str:
    """``text`` with anything that may be a secret replaced by ``***``, so it is safe to print or log: what an
    address carries before its last "@" (a token, or user:password), and its query string. Generous on purpose: a
    path holding "@" is masked too, which costs only detail in a message. A ``file:`` path carries no secret."""
    if text.strip().lower().startswith("file:"):
        return text
    hidden = [False] * len(text)
    known = _KNOWN_PREFIX.match(text)
    start = known.end() if known else 0  # an unknown "scheme" may itself be a token: hide it with the rest
    at = text.rfind("@", start)  # a version range never holds "@", so one after a "#" is still in a password
    for i in range(start, max(at, start)):
        hidden[i] = True
    query = text.find("?", start)  # in a range too: a source carries no "?" anywhere
    if query >= 0:
        end = text.find("#", query)
        for i in range(query + 1, end if end >= 0 else len(text)):
            hidden[i] = True
    out: list[str] = []
    for i, char in enumerate(text):
        if not hidden[i]:
            out.append(char)
        elif i == 0 or not hidden[i - 1]:
            out.append("***")
    return "".join(out)


_ADDRESS = re.compile(r"\s*(?:https?|github\+https?|gitlab\+https?)://([^/?#]*)", re.I)


def _clearly_secret_free(text: str) -> bool:
    """Whether ``text`` is an address whose "@" can only be part of its path: its host part is a real host (so no
    password hides behind an empty one, as in https:///user:password@host, or behind "host:"), with no "@" after a
    "#" and no "?"."""
    found = _ADDRESS.match(text)
    if not found or "?" in text or "@" in text.partition("#")[2]:
        return False
    authority = found.group(1)
    return authority.isascii() and bool(_HOST.match(authority.lower()))  # a real host: not empty, no "\\" or "@"


def is_valid(text: str) -> bool:
    """Whether ``text`` is a source neoc accepts; one that is never carries credentials or a query string."""
    try:
        _parse(text)
    except (SpecifierError, RequirementError):
        return False
    return True


def carries_no_secret(text: str) -> bool:
    """Whether ``text`` can be printed as it is: a source neoc accepts, or an address whose "@" is in its path."""
    return is_valid(text) or _clearly_secret_free(text)


def looks_like_source(word: str) -> bool:
    """Whether a word may be a source carrying a secret: it starts like a remote source, has a ":" before an "@",
    or has a query string ("?" then "="). A module name such as simd_json@0.1.5 does not."""
    if word.lower().startswith("file:"):
        return False
    return bool(_KNOWN_PREFIX.match(word)) or (":" in word.partition("@")[0] and "@" in word) or "=" in word.partition("?")[2]


_WORD = re.compile(r"[^\s,()\[\]{}<>]+")
_EDGES = "'\"`:;.!"


def scrub(line: str) -> str:
    """``line`` with every word in it that may be a source carrying a secret masked: the last guard before anything
    neoc prints, whatever the message was built from (a neoc.lock, a dependency's name, an option's value)."""

    def masked(found: re.Match) -> str:
        word = found.group(0)
        core = word.strip(_EDGES)
        if not core or not looks_like_source(core) or carries_no_secret(core):
            return word  # a source neoc accepts carries no secret, and prints as it is
        at = word.index(core)
        return word[:at] + mask(core) + word[at + len(core):]

    return _WORD.sub(masked, line)


def parse(text: str) -> Specifier:
    """Parse one specifier. Raises ``SpecifierError`` with a fix for every malformed or unsupported input; its
    message never carries a token, password or query string from ``text``: a refused source that may carry one is
    explained from its masked form, so no message can quote what was hidden."""
    try:
        return _parse(text)
    except (SpecifierError, RequirementError):  # a range after "#" is refused as a RequirementError
        safe = mask(text)
        if safe == text or _clearly_secret_free(text):
            raise  # nothing to hide: the refusal names what is really wrong, with the source as typed
    refusal: SpecifierError | RequirementError = SpecifierError(f"{safe!r} carries credentials or a query string", fix="remove them; neoc never stores or sends a secret in a source")
    try:
        _parse(safe)  # refuses it too: the mask keeps the "@" or "?" before what it hid
    except (SpecifierError, RequirementError) as error:
        refusal = error
    raise refusal from None


def _parse(text: str) -> Specifier:
    raw = text
    text = text.strip()
    if text == "":
        raise SpecifierError("an empty dependency source", fix=f"use one of: {_SUPPORTED}")
    _reject_unsupported(text)

    scheme, sep, rest = text.partition(":")
    lowered = scheme.lower()
    if not sep or lowered not in ("github", "gitlab", "github+https", "gitlab+https", "https", "file"):
        _reject_schemeless(text)
        if not sep:
            raise SpecifierError(f"{raw!r} has no source type", fix=f"use one of: {_SUPPORTED}")
        raise SpecifierError(f"{raw!r}: unknown source type {scheme + ':'!r}", fix=f"use one of: {_SUPPORTED}")

    if lowered == "file":
        return _parse_file(rest, raw)

    if lowered in ("github", "gitlab"):
        body, _, fragment = rest.partition("#")
        has_fragment = "#" in rest
        if any(c.isspace() for c in body):
            raise SpecifierError(f"{raw!r} contains a space")
        path = _forge_path(lowered, FORGE_HOSTS[lowered], body, raw)
        requirement = _requirement_fragment(fragment.strip(), raw) if has_fragment else None
        return Specifier("forge", raw, forge=lowered, host=FORGE_HOSTS[lowered], path=path, requirement=requirement)

    # github+https, gitlab+https, https: a URL
    forge = lowered.split("+")[0] if "+" in lowered else None
    url_text = text[len(scheme) + 1 :] if forge else text
    if forge:
        url_text = "https:" + url_text
    try:
        parts = urlsplit(url_text)
    except ValueError:  # an unclosed [ in the host, or a host that changes under Unicode normalisation
        raise SpecifierError(f"{raw!r} has a host neoc cannot read", fix="write the host in plain ASCII, such as https://cdn.example.com/neoc/x/") from None
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise SpecifierError(
            f"{raw!r} contains credentials; tokens never go in a source (they end up in neoc.toml and logs)",
            fix="remove them and set NEOC_TOKEN_<HOST> (or sign in with gh / glab)",
        )
    if parts.query:
        raise SpecifierError(f"{raw!r} has a query string ('?…'), which a source cannot carry")
    host = (parts.hostname or "").lower()
    try:
        port = parts.port
    except ValueError:
        port = 0
    if port == 0:
        raise SpecifierError(f"{raw!r} has a port that is not a number from 1 to 65535")
    port = None if port == 443 else port
    hostport = f"{host}:{port}" if port else host
    if not host or not _HOST.match(hostport):
        raise SpecifierError(f"{raw!r} has no valid host")
    path = unquote(parts.path)
    fragment = parts.fragment
    has_fragment = "#" in url_text

    if forge:
        if hostport == FORGE_HOSTS[forge]:
            # github+https://github.com/o/r is just github:o/r; on another port it is another server
            spec = parse(f"{forge}:{path.lstrip('/')}" + (f"#{fragment}" if has_fragment else ""))
            return Specifier(**{**spec.__dict__, "raw": raw})
        segments = _forge_path(forge, hostport, path.lstrip("/"), raw)
        requirement = _requirement_fragment(fragment.strip(), raw) if has_fragment else None
        return Specifier("forge", raw, forge=forge, host=hostport, path=segments, requirement=requirement)

    return _parse_https(raw, hostport, path, fragment, has_fragment)


def _parse_https(raw: str, host: str, path: str, fragment: str, has_fragment: bool) -> Specifier:
    segments = [s for s in path.split("/") if s != ""]
    if any(s in (".", "..") for s in segments):
        raise SpecifierError(f"{raw!r} contains '.' or '..' in its path")
    # a forge project's own page is that forge, not a folder; its '#' part is a range, and a #sha256= pin is refused
    forge = "github" if host == "github.com" and len(segments) == 2 else (
        "gitlab" if host == "gitlab.com" and len(segments) >= 2 and "-" not in segments else None
    )
    if forge is not None:
        if has_fragment:
            _requirement_fragment(fragment.strip(), raw)
        spec = parse(f"{forge}:{'/'.join(segments)}" + (f"#{fragment}" if has_fragment else ""))
        return Specifier(**{**spec.__dict__, "raw": raw})
    if not segments:
        raise SpecifierError(f"{raw!r} points at a site's root; point at the folder that holds the module's release files")
    last = segments[-1].lower()
    if last == "neoc-release.json":
        segments = segments[:-1]  # someone pasted the index itself: the folder is what is meant
    elif last.endswith((".tar.gz", ".tgz", ".zip", ".so", ".dylib", ".dll")):
        folder = "https://" + host + "/" + "/".join(segments[:-1]) + "/"
        raise SpecifierError(
            f"{raw!r} points at one file, which is one platform's build; an https: source is the folder holding every platform's files",
            fix=f"use {folder}",
        )
    index_sha256 = None
    if has_fragment:
        if not fragment.startswith("sha256="):
            raise SpecifierError(
                f"{raw!r}: an https: folder is one fixed version, so it takes no version range; only #sha256= is allowed",
                fix="put the version in the folder's address, such as …/fast_hash/1.2.0/",
            )
        value = fragment[len("sha256=") :]
        if not _SHA256.match(value):
            raise SpecifierError(f"{raw!r}: #sha256= needs 64 hexadecimal characters")
        index_sha256 = value.lower()
    url = "https://" + host + "/" + "/".join(segments) + "/"
    return Specifier("https", raw, host=host, url=url, index_sha256=index_sha256)


def _parse_file(rest: str, raw: str) -> Specifier:
    if "#" in rest:
        raise SpecifierError(f"{raw!r}: a file: source takes no '#…' part; it is whatever is at that path")
    if rest.startswith("//"):
        authority, slash, path = rest[2:].partition("/")
        if authority not in ("", "localhost"):
            if authority in (".", ".."):
                raise SpecifierError(
                    f"{raw!r}: 'file://' must be followed by an absolute path, so 'file://../' is not a relative path",
                    fix=f"write file:{rest[2:]} for a path relative to this project",
                )
            raise SpecifierError(f"{raw!r}: file:// names host {authority!r}; only local paths are supported")
        path = unquote("/" + path) if slash else ""
    else:
        path = rest
    if path == "":
        raise SpecifierError(f"{raw!r} has no path")
    if path.startswith("~"):
        raise SpecifierError(f"{raw!r}: '~' is not expanded (it differs on every machine)", fix="use a path relative to the project")
    if "\\" in path:
        raise SpecifierError(f"{raw!r} uses backslashes", fix="use forward slashes, which work on every platform")
    return Specifier("file", raw, file_path=path)


def _reject_schemeless(text: str) -> None:
    if re.fullmatch(r"[A-Za-z0-9_.-]+", text):
        raise SpecifierError(
            f"{text!r} is a bare name; neoc has no catalogue yet, so a dependency is always a full source",
            fix="use github:owner/repo (or gitlab:, https:, file:)",
        )
    if text.startswith(("./", "../", "/")):
        raise SpecifierError(f"{text!r} is a path without file:", fix=f"write file:{text}")
    if re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+(#.*)?", text):
        raise SpecifierError(f"{text!r} has no source type", fix=f"write github:{text} (or gitlab:{text})")
    if re.match(r"^[a-z0-9-]+(\.[a-z0-9-]+)+/", text, re.I):
        raise SpecifierError(f"{text!r} has no scheme", fix=f"write https://{text}")


def is_identifier(name: str) -> bool:
    return bool(_IDENTIFIER.match(name))
