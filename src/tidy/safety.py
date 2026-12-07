"""Paths tidy is not allowed to clean.

The deny list is /System, the system /Library (never ~/Library), other
users' home folders, ~/Documents, ~/Desktop, and every path in
``data/protect.txt``. Rule anchors are checked against this list in tests,
and every Trash candidate is checked again at runtime.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


class ProtectedPathError(Exception):
    """A candidate resolved inside a path tidy must not touch."""

    def __init__(self, path: Path, prefix: Path) -> None:
        self.path = path
        self.prefix = prefix
        super().__init__(f"{path} is inside protected prefix {prefix}")


def resolve_path(path: Path | str) -> Path:
    return Path(path).expanduser().resolve(strict=False)


def contains(prefix: Path, path: Path) -> bool:
    try:
        path.relative_to(prefix)
    except ValueError:
        return False
    return True


def other_user_root(path: Path, home: Path) -> Path | None:
    """Return ``/Users/<name>`` or ``/home/<name>`` when ``path`` is not ours.

    The directories do not have to exist. A path is ours only when it lives
    under the same home root as ``home``.
    """
    parts = path.parts
    if len(parts) < 3 or parts[0] != "/":
        return None
    if parts[1] not in {"Users", "home"}:
        return None
    root = Path("/", parts[1], parts[2])
    home_parts = home.parts
    if (
        len(home_parts) >= 3
        and home_parts[0] == "/"
        and home_parts[1] == parts[1]
        and home_parts[2] == parts[2]
    ):
        return None
    return root


def _existing_other_homes(home: Path) -> list[Path]:
    found: list[Path] = []
    for base in (Path("/Users"), Path("/home")):
        if not base.is_dir():
            continue
        try:
            children = list(base.iterdir())
        except OSError:
            continue
        for child in children:
            try:
                if not child.is_dir():
                    continue
                resolved = child.resolve(strict=False)
            except OSError:
                continue
            if resolved == home:
                continue
            found.append(resolved)
    return found


def _strip_comment(line: str) -> str:
    if line.lstrip().startswith("#"):
        return ""
    if " #" in line:
        line = line.split(" #", 1)[0]
    return line.strip()


def load_protect_entries(protect_file: Path, home: Path) -> list[Path]:
    if not protect_file.is_file():
        return []
    entries: list[Path] = []
    text = protect_file.read_text(encoding="utf-8")
    for raw in text.splitlines():
        line = _strip_comment(raw)
        if not line:
            continue
        expanded = Path(line).expanduser()
        if not expanded.is_absolute():
            expanded = home / expanded
        entries.append(resolve_path(expanded))
    return entries


# Directory units must never swallow one of these in a single Trash move.
# Files inside them can still match a file-level rule.
_BROAD_RELATIVE = (
    Path("."),
    Path("Library"),
    Path("Library/Application Support"),
    Path("Library/Caches"),
    Path("Library/Preferences"),
    Path("Library/Containers"),
    Path("Library/LaunchAgents"),
    Path("Library/Logs"),
    Path("Library/Developer"),
)


@dataclass(frozen=True)
class SafetyPolicy:
    home: Path
    prefixes: tuple[Path, ...]

    def matching_prefix(self, path: Path | str) -> Path | None:
        resolved = resolve_path(path)
        for prefix in self.prefixes:
            if contains(prefix, resolved):
                return prefix
        return other_user_root(resolved, self.home)

    def is_protected(self, path: Path | str) -> bool:
        return self.matching_prefix(path) is not None

    def ensure_safe(self, path: Path | str) -> Path:
        resolved = resolve_path(path)
        prefix = self.matching_prefix(resolved)
        if prefix is not None:
            raise ProtectedPathError(resolved, prefix)
        return resolved

    def is_too_broad(self, path: Path | str) -> bool:
        resolved = resolve_path(path)
        for relative in _BROAD_RELATIVE:
            if resolved == resolve_path(self.home / relative):
                return True
        return False

    def ensure_deletable(self, path: Path | str) -> Path:
        """Return a resolved path that may be moved to the Trash.

        The path must sit strictly inside the current user's home, outside
        every protected prefix, and must not be the home folder or a
        top-level Library directory.
        """
        resolved = self.ensure_safe(path)
        if resolved == self.home or not contains(self.home, resolved):
            raise ProtectedPathError(resolved, self.home)
        if self.is_too_broad(resolved):
            raise ProtectedPathError(resolved, resolved)
        return resolved


def load_policy(home: Path | None = None, protect_file: Path | None = None) -> SafetyPolicy:
    home_resolved = resolve_path(home or Path.home())
    prefixes = [
        resolve_path(Path("/System")),
        resolve_path(Path("/Library")),
        resolve_path(home_resolved / "Documents"),
        resolve_path(home_resolved / "Desktop"),
    ]
    prefixes.extend(_existing_other_homes(home_resolved))
    if protect_file is not None:
        prefixes.extend(load_protect_entries(protect_file, home_resolved))
    unique: list[Path] = []
    seen: set[str] = set()
    for prefix in prefixes:
        key = os.fspath(prefix)
        if key in seen:
            continue
        seen.add(key)
        unique.append(prefix)
    return SafetyPolicy(home_resolved, tuple(unique))
