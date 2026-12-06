"""Names and paths that come from outside neoc (an index, neoc.lock, a folder's notes) before they touch the disk.

Every file name a source or a file on disk gives neoc is checked where it is read, and refused if it could reach
outside the place neoc writes it to. The places that write or delete check again with ``inside``, so a path that
skipped the first check still cannot escape.
"""

from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath

MODULE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
SHA256 = re.compile(r"[0-9a-f]{64}")


def is_module_name(text: object) -> bool:
    """A name Lua can require and a library can export as ``luaopen_<name>``."""
    return isinstance(text, str) and MODULE_NAME.fullmatch(text) is not None


def is_sha256(text: object) -> bool:
    return isinstance(text, str) and SHA256.fullmatch(text) is not None


def is_relative_file(text: object) -> bool:
    """A path to a file below a folder, written with ``/``: no root, drive, ``..``, ``.`` or empty part, and no
    ``.complete`` part in any letter case, which is the store's mark of a finished folder."""
    if not isinstance(text, str) or not text or "\\" in text or ":" in text or "\x00" in text:
        return False
    return not PurePosixPath(text).is_absolute() and all(part.lower() not in ("", ".", "..", ".complete") for part in text.split("/"))


def is_entry_name(text: object) -> bool:
    """One entry directly in a folder (a module's folder or library), never a path."""
    return is_relative_file(text) and "/" not in str(text)


def inside(root: Path, relative: str) -> Path:
    """``root / relative``, after checking again that it stays below ``root``."""
    assert is_relative_file(relative), relative
    return root / relative


def umask() -> int:
    """This process's umask (read by setting it and putting it back; neoc is single-threaded)."""
    mask = os.umask(0)
    os.umask(mask)
    return mask


def ordinary(path: Path) -> Path:
    """Give a file or folder made by ``tempfile`` (private: 0600 or 0700) the permissions any new file gets, before it
    is put in place."""
    os.chmod(path, (0o777 if path.is_dir() else 0o666) & ~umask())
    return path
