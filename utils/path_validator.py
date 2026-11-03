"""Path checks used before any write operation."""

from __future__ import annotations

import os
from pathlib import Path


def real(path: Path | str) -> Path:
    """Resolve a path without requiring it to exist."""
    return Path(os.path.realpath(path))


def is_within(path: Path | str, root: Path | str) -> bool:
    """True if `path` resolves to `root` or something beneath it."""
    p, r = real(path), real(root)
    return p == r or r in p.parents


def paths_overlap(a: Path | str, b: Path | str) -> bool:
    """True if either path contains the other (after resolving symlinks)."""
    return is_within(a, b) or is_within(b, a)


def describe_existing(path: Path) -> str | None:
    """Describe what currently occupies `path`, or None if nothing does."""
    if path.is_symlink():
        target = os.readlink(path)
        if not path.exists():
            return f"broken symlink -> {target}"
        return f"symlink -> {target}"
    if path.is_dir():
        return "existing directory"
    if path.exists():
        return "existing file"
    return None
