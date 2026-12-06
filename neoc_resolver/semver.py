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

_NUM = r"(?:0|[1-9][0-9]*)"
_IDENT = r"[0-9A-Za-z-]+"
_VERSION_RE = re.compile(
    rf"^(?P<major>{_NUM})\.(?P<minor>{_NUM})\.(?P<patch>{_NUM})"
    rf"(?:-(?P<pre>{_IDENT}(?:\.{_IDENT})*))?"
    rf"(?:\+(?P<build>{_IDENT}(?:\.{_IDENT})*))?"
)
_U64 = 2**64 - 1  # Rust's semver keeps each number in a u64 and refuses a larger one


def _too_large(parts: list[str]) -> str | None:
    """The first number in ``parts`` that does not fit in a u64, if any (checked by length before any int())."""
    return next((n for n in parts if len(n) > 20 or int(n) > _U64), None)


def _short(text: str) -> str:
    """``text`` cut to a length an error can show."""
    return text if len(text) <= 40 else text[:39] + "…"


def _pre_key(ident: str) -> tuple:
    # SemVer 11.4: numeric identifiers sort numerically (by length, then digits, so any size works) and before
    # alphanumeric ones
    return (0, len(ident), ident) if ident.isascii() and ident.isdigit() else (1, ident)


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
        stripped = text
        if stripped[:1] in ("v", "V") and _VERSION_RE.fullmatch(stripped[1:]):
            raise VersionError(f"version {text!r} has a 'v' prefix", fix=f"write {stripped[1:]!r}")
        match = _VERSION_RE.fullmatch(stripped)
        if not match:
            raise VersionError(
                f"{text!r} is not a version: expected MAJOR.MINOR.PATCH (such as 1.4.2), "
                "optionally with -prerelease and +build, and no leading zeros"
            )
        large = _too_large([match["major"], match["minor"], match["patch"]])
        if large is not None:
            raise VersionError(f"{_short(text)!r}: {_short(large)} is larger than a version number can be")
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
    rf"(?P<op>\^|~|=|>=|<=|>|<)?"
    rf"(?P<major>{_NUM}|\*|x|X)"
    rf"(?:\.(?P<minor>{_NUM}|\*|x|X)"
    rf"(?:\.(?P<patch>{_NUM}|\*|x|X)"
    rf"(?:-(?P<pre>{_IDENT}(?:\.{_IDENT})*))?"
    rf"(?:\+(?P<build>{_IDENT}(?:\.{_IDENT})*))?)?)?"
)


def _pre_order(pre: tuple[str, ...]) -> tuple:
    """How a prerelease part sorts: a release (no part) after every prerelease, identifiers as in SemVer 11.4."""
    return (1,) if not pre else (0, tuple(_pre_key(i) for i in pre))


@dataclass(frozen=True)
class Comparator:
    """One comparator, matched the way Rust's ``semver`` crate (1.0) matches it: by its operator and the parts written.

    A version is compared part by part with what was written, never with a computed bound, so ``^1`` stops at
    major 1 and never lets in ``2.0.0-alpha.1`` (which sorts below ``2.0.0``)."""

    text: str
    op: str                     # "=", ">", ">=", "<", "<=", "~", "^", or "*" for anything
    major: int = 0
    minor: int | None = None
    patch: int | None = None
    pre: tuple[str, ...] = ()

    def matches(self, v: Version) -> bool:
        op = self.op
        if op == "*":
            return True
        if op == "=":
            return self._exact(v)
        if op == ">":
            return self._beyond(v, 1)
        if op == ">=":
            return self._exact(v) or self._beyond(v, 1)
        if op == "<":
            return self._beyond(v, -1)
        if op == "<=":
            return self._exact(v) or self._beyond(v, -1)
        if op == "~":
            return self._tilde(v)
        return self._caret(v)

    def _exact(self, v: Version) -> bool:
        return (
            v.major == self.major
            and self.minor in (None, v.minor)
            and self.patch in (None, v.patch)
            and v.pre == self.pre
        )

    def _beyond(self, v: Version, sign: int) -> bool:
        """Whether ``v`` is past what was written: above it for sign 1, below it for sign -1. An unwritten part ends it."""
        for have, want in ((v.major, self.major), (v.minor, self.minor), (v.patch, self.patch)):
            if want is None:
                return False
            if have != want:
                return (have - want) * sign > 0
        return (_pre_order(v.pre) > _pre_order(self.pre)) if sign > 0 else (_pre_order(v.pre) < _pre_order(self.pre))

    def _tilde(self, v: Version) -> bool:
        if v.major != self.major or self.minor not in (None, v.minor):
            return False
        if self.patch is not None and v.patch != self.patch:
            return v.patch > self.patch
        return _pre_order(v.pre) >= _pre_order(self.pre)

    def _caret(self, v: Version) -> bool:
        if v.major != self.major:
            return False
        if self.minor is None:
            return True
        if self.patch is None:
            return v.minor >= self.minor if self.major > 0 else v.minor == self.minor
        if self.major > 0:
            if v.minor != self.minor:
                return v.minor > self.minor
        elif self.minor > 0:
            if v.minor != self.minor:
                return False
        elif v.minor != self.minor or v.patch != self.patch:
            return False
        if v.patch != self.patch:
            return v.patch > self.patch
        return _pre_order(v.pre) >= _pre_order(self.pre)

    def lets_in(self, v: Version) -> bool:
        """Whether this comparator names a prerelease of ``v``'s own release, which is what lets a prerelease match."""
        return bool(self.pre) and (self.major, self.minor, self.patch) == v.triple


def _is_wild(part: str | None) -> bool:
    return part in ("*", "x", "X")


def _parse_comparator(text: str, whole: str) -> Comparator:
    match = _COMPARATOR_RE.fullmatch(text)
    if match and _is_wild(match["major"]):
        raise RequirementError(f"{whole!r}: {text!r} is not a version comparator", fix="'*' alone means any version; it takes no operator and no other comparator")
    if not match:
        if re.match(r"^(\^|~|=|>=|<=|>|<)?[0-9]+(\.[0-9]+)?-", text):
            raise RequirementError(f"{whole!r}: a prerelease needs a full version, as in 1.2.3-beta.1")
        raise RequirementError(f"{whole!r}: {text!r} is not a version comparator")
    op = match["op"] or "^"
    raw = [match["major"], match["minor"], match["patch"]]
    large = _too_large([r for r in raw if r is not None and not _is_wild(r)])
    if large is not None:
        raise RequirementError(f"{_short(whole)!r}: {_short(large)} is larger than a version number can be")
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
    if wild_seen and (match["pre"] or match["build"]):
        raise RequirementError(f"{whole!r}: {text!r} has a prerelease or build after a wildcard")
    if wild_seen:
        op = "="  # 1.* means =1, 1.2.* means =1.2
    for ident in pre:
        if ident.isdigit() and len(ident) > 1 and ident.startswith("0"):
            raise RequirementError(f"{whole!r}: the prerelease part {ident!r} has a leading zero")
    return Comparator(text, op, parts[0], *(parts[1:] + [None, None])[:2], pre=pre)


def _tighten(piece: str) -> str:
    """``piece`` with the spaces after its operator removed (the operator is read greedily, as Rust reads it)."""
    op = next((o for o in (">=", "<=", "=", ">", "<", "~", "^") if piece.startswith(o)), "")
    return op + piece[len(op):].lstrip(" ")


@dataclass(frozen=True)
class Requirement:
    """A comma-separated list of comparators that must all hold. ``Requirement.parse('')`` is refused; use ``*``."""

    comparators: tuple[Comparator, ...]
    text: str

    @classmethod
    def parse(cls, text: str) -> "Requirement":
        whole = text.strip(" ")
        if whole in ("*", "x", "X"):
            return cls((Comparator(whole, "*"),), whole)
        if "||" in whole:
            raise RequirementError(f"{whole!r}: '||' (npm syntax) is not supported", fix="use one range, such as ^1.2")
        if re.search(r"[0-9]\s+-\s+[0-9]", whole):
            raise RequirementError(f"{whole!r}: hyphen ranges (npm syntax) are not supported", fix="write >=1.2, <1.5")
        if re.match(r"^[\^~=<>]*\s*[vV]\d", whole):
            spelled = re.sub(r"[vV](?=\d)", "", whole, count=1)
            raise RequirementError(f"{whole!r} has a 'v' prefix", fix=f"write {spelled!r}")
        pieces = [p.strip(" ") for p in whole.split(",")]
        if any(not p for p in pieces):
            raise RequirementError(f"{whole!r} has an empty comparator between commas")
        if len(pieces) > 32:
            raise RequirementError(f"{whole!r} has more than 32 comparators")
        # as in Rust's semver, a space may stand around a comparator and after its operator, and nowhere else:
        # "1 2" is not 12, and "> = 1" is not ">= 1"
        split = next((p for p in pieces if re.match(r"[\^~=<>]+ +[\^~=<>]", p)), None)
        if split is not None:
            raise RequirementError(f"{whole!r}: {split!r} is not a version comparator", fix="write an operator without spaces inside it, such as >=1.2")
        tight = [_tighten(p) for p in pieces]
        comparators = tuple(_parse_comparator(p, whole) for p in tight)
        return cls(comparators, ", ".join(tight))

    def matches(self, v: Version) -> bool:
        if not all(c.matches(v) for c in self.comparators):
            return False
        if v.is_prerelease:
            # Cargo: a prerelease only matches when a comparator names a prerelease of the same release
            return any(c.lets_in(v) for c in self.comparators)
        return True

    def __str__(self) -> str:
        return self.text
