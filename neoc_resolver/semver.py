"""Versions and version requirements, with Cargo's semantics.

Why Cargo's: it is the requirement language Rust module authors already write in their own Cargo.toml, its default
(a bare ``1.2`` means ``^1.2``) makes the safe choice the short one, and its compatibility rule (the leftmost non-zero
component) is what decides which versions may coexist (see ``compat_key``).

Deliberately *not* accepted, each with an error that names the Cargo spelling: npm's ``||`` and hyphen ranges
(``1.2 - 1.4``), a ``v`` prefix, and leading zeros.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import total_ordering

from .errors import RequirementError, VersionError

_NUM = r"(?:0|[1-9]\d*)"
_IDENT = r"[0-9A-Za-z-]+"
_VERSION_RE = re.compile(
    rf"^(?P<major>{_NUM})\.(?P<minor>{_NUM})\.(?P<patch>{_NUM})"
    rf"(?:-(?P<pre>{_IDENT}(?:\.{_IDENT})*))?"
    rf"(?:\+(?P<build>{_IDENT}(?:\.{_IDENT})*))?$"
)


def _pre_key(ident: str) -> tuple[int, int | str]:
    # SemVer 11.4: numeric identifiers sort numerically and before alphanumeric ones
    return (0, int(ident)) if ident.isdigit() else (1, ident)


@total_ordering
@dataclass(frozen=True)
class Version:
    major: int
    minor: int
    patch: int
    pre: tuple[str, ...] = ()
    build: str = ""

    @classmethod
    def parse(cls, text: str) -> "Version":
        stripped = text.strip()
        if stripped[:1] in ("v", "V") and _VERSION_RE.match(stripped[1:]):
            raise VersionError(f"version {text!r} has a 'v' prefix", fix=f"write {stripped[1:]!r}")
        match = _VERSION_RE.match(stripped)
        if not match:
            raise VersionError(
                f"{text!r} is not a version: expected MAJOR.MINOR.PATCH (such as 1.4.2), "
                "optionally with -prerelease and +build, and no leading zeros"
            )
        pre = tuple(match["pre"].split(".")) if match["pre"] else ()
        for ident in pre:
            if ident.isdigit() and len(ident) > 1 and ident.startswith("0"):
                raise VersionError(f"{text!r}: the prerelease part {ident!r} has a leading zero")
        return cls(int(match["major"]), int(match["minor"]), int(match["patch"]), pre, match["build"] or "")

    @property
    def triple(self) -> tuple[int, int, int]:
        return (self.major, self.minor, self.patch)

    @property
    def is_prerelease(self) -> bool:
        return bool(self.pre)

    def _key(self):
        # a release sorts after its prereleases; build metadata never takes part in ordering (SemVer 10)
        pre = (1,) if not self.pre else (0, tuple(_pre_key(i) for i in self.pre))
        return (self.major, self.minor, self.patch, pre)

    def __lt__(self, other: "Version") -> bool:
        return self._key() < other._key()

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Version) and self._key() == other._key()

    def __hash__(self) -> int:
        return hash(self._key())

    def __str__(self) -> str:
        text = f"{self.major}.{self.minor}.{self.patch}"
        if self.pre:
            text += "-" + ".".join(self.pre)
        if self.build:
            text += "+" + self.build
        return text



def compat_key(version: Version) -> tuple:
    """The Cargo compatibility class: versions with the same key are semver-compatible and are unified into one.

    ``1.4.2`` and ``1.9.0`` share ``(1,)``; ``0.2.3`` and ``0.2.9`` share ``(0, 2)``; ``0.0.3`` is alone in
    ``(0, 0, 3)``. Prereleases belong to the class of their release (``2.0.0-rc.1`` is in ``(2,)``).
    """
    if version.major > 0:
        return (version.major,)
    if version.minor > 0:
        return (0, version.minor)
    return (0, 0, version.patch)


def compat_label(key: tuple) -> str:
    return {1: "{}.x", 2: "{}.{}.x", 3: "{}.{}.{}"}[len(key)].format(*key)


# --- requirements -------------------------------------------------------------------------------------------------

_COMPARATOR_RE = re.compile(
    rf"^(?P<op>\^|~|=|>=|<=|>|<)?\s*"
    rf"(?P<major>{_NUM}|\*|x|X)"
    rf"(?:\.(?P<minor>{_NUM}|\*|x|X)"
    rf"(?:\.(?P<patch>{_NUM}|\*|x|X)"
    rf"(?:-(?P<pre>{_IDENT}(?:\.{_IDENT})*))?"
    rf"(?:\+(?P<build>{_IDENT}(?:\.{_IDENT})*))?)?)?$"
)


@dataclass(frozen=True)
class _Bound:
    version: Version
    inclusive: bool


@dataclass(frozen=True)
class Comparator:
    text: str
    lower: _Bound | None
    upper: _Bound | None
    pre_triple: tuple[int, int, int] | None  # the release whose prereleases this comparator lets in

    def matches(self, v: Version) -> bool:
        if self.lower is not None:
            if v < self.lower.version or (v == self.lower.version and not self.lower.inclusive):
                return False
        if self.upper is not None:
            if v > self.upper.version or (v == self.upper.version and not self.upper.inclusive):
                return False
        return True


def _v(major: int, minor: int = 0, patch: int = 0, pre: tuple[str, ...] = ()) -> Version:
    return Version(major, minor, patch, pre)


def _is_wild(part: str | None) -> bool:
    return part in ("*", "x", "X")


def _parse_comparator(text: str, whole: str) -> Comparator:
    match = _COMPARATOR_RE.match(text)
    if not match:
        if re.match(r"^(\^|~|=|>=|<=|>|<)?\d+(\.\d+)?-", text):
            raise RequirementError(f"{whole!r}: a prerelease needs a full version, as in 1.2.3-beta.1")
        raise RequirementError(f"{whole!r}: {text!r} is not a version comparator")
    op = match["op"] or "^"
    raw = [match["major"], match["minor"], match["patch"]]
    pre = tuple(match["pre"].split(".")) if match["pre"] else ()
    # a wildcard ends the version: 1.*.3 is meaningless
    parts: list[int] = []
    wild_seen = False
    for part in raw:
        if part is None:
            break
        if _is_wild(part):
            wild_seen = True
            continue
        if wild_seen:
            raise RequirementError(f"{whole!r}: {text!r} has a number after a wildcard")
        parts.append(int(part))
    if wild_seen and match["op"] not in (None, "="):
        raise RequirementError(f"{whole!r}: {text!r} combines {op!r} with a wildcard", fix="use 1.* or ^1 instead")
    if wild_seen:
        op = "="  # 1.* means =1, 1.2.* means =1.2, * means anything
    n = len(parts)
    pre_triple = tuple(parts) if pre else None  # type: ignore[assignment]

    if n == 0:  # *
        return Comparator(text, None, None, None)

    major = parts[0]
    minor = parts[1] if n > 1 else 0
    patch = parts[2] if n > 2 else 0
    base = _v(major, minor, patch, pre)

    def next_of(level: int) -> Version:  # the first version past a partial one: 1 -> 2.0.0, 1.2 -> 1.3.0
        return _v(major + 1) if level == 1 else _v(major, minor + 1)

    lower: _Bound | None
    upper: _Bound | None
    if op == "=":
        if n == 3:
            lower, upper = _Bound(base, True), _Bound(base, True)
        else:
            lower, upper = _Bound(base, True), _Bound(next_of(n), False)
    elif op == "^":
        if major > 0 or n == 1:
            upper = _Bound(_v(major + 1), False)
        elif minor > 0 or n == 2:
            upper = _Bound(_v(0, minor + 1), False)
        else:
            upper = _Bound(_v(0, 0, patch + 1), False)
        lower = _Bound(base, True)
    elif op == "~":
        lower = _Bound(base, True)
        upper = _Bound(next_of(2) if n >= 2 else next_of(1), False)
    elif op == ">":
        lower, upper = (_Bound(base, False), None) if n == 3 else (_Bound(next_of(n), True), None)
    elif op == ">=":
        lower, upper = _Bound(base, True), None
    elif op == "<":
        lower, upper = None, _Bound(base, False)
    elif op == "<=":
        lower, upper = (None, _Bound(base, True)) if n == 3 else (None, _Bound(next_of(n), False))
    else:  # pragma: no cover - the regex admits nothing else
        raise RequirementError(f"{whole!r}: unknown operator {op!r}")
    return Comparator(text, lower, upper, pre_triple)


@dataclass(frozen=True)
class Requirement:
    """A comma-separated list of comparators that must all hold. ``Requirement.parse('')`` is refused; use ``*``."""

    comparators: tuple[Comparator, ...]
    text: str

    @classmethod
    def parse(cls, text: str) -> "Requirement":
        whole = text.strip()
        if "||" in whole:
            raise RequirementError(f"{whole!r}: '||' (npm syntax) is not supported", fix="use one range, such as ^1.2")
        if re.search(r"\d\s+-\s+\d", whole):
            raise RequirementError(f"{whole!r}: hyphen ranges (npm syntax) are not supported", fix="write >=1.2, <1.5")
        if re.match(r"^[\^~=<>]*\s*[vV]\d", whole):
            spelled = re.sub(r"[vV](?=\d)", "", whole, count=1)
            raise RequirementError(f"{whole!r} has a 'v' prefix", fix=f"write {spelled!r}")
        pieces = [p.strip() for p in whole.split(",")]
        if any(not p for p in pieces):
            raise RequirementError(f"{whole!r} has an empty comparator between commas")
        comparators = tuple(_parse_comparator(p.replace(" ", ""), whole) for p in pieces)
        return cls(comparators, ", ".join(p.replace(" ", "") for p in pieces))

    def matches(self, v: Version) -> bool:
        if not all(c.matches(v) for c in self.comparators):
            return False
        if v.is_prerelease:
            # Cargo: a prerelease only matches when a comparator names a prerelease of the same release
            return any(c.pre_triple == v.triple for c in self.comparators)
        return True

    def __str__(self) -> str:
        return self.text
