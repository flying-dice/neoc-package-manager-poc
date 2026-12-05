"""Every failure the resolver can report.

Each error carries a plain-language message and, where one exists, a single command or edit that fixes it. The CLI
prints ``message`` and then ``fix`` on its own line; tests assert on both.
"""

from __future__ import annotations


class NeocError(Exception):
    """Base class. ``code`` is a stable identifier that tests and docs refer to."""

    code = "error"

    def __init__(self, message: str, fix: str | None = None):
        super().__init__(message)
        self.message = message
        self.fix = fix


class VersionError(NeocError):
    code = "version"


class RequirementError(NeocError):
    code = "requirement"


class SpecifierError(NeocError):
    code = "specifier"


class SourceError(NeocError):
    code = "source"


class ResolutionError(NeocError):
    code = "resolution"


class IntegrityError(NeocError):
    code = "integrity"


class LockError(NeocError):
    code = "lock"


class RequireError(NeocError):
    code = "require"


class PermissionDenied(NeocError):
    code = "permission"


class FolderError(NeocError):
    code = "folder"


class ShipError(NeocError):
    code = "ship"
