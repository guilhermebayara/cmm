"""Move a path to the Trash with send2trash and remember where it landed.

send2trash does not return the Trash path or the original path. tidy
snapshots the Trash directories around the call so ``tidy undo`` can move
the file back.
"""

from __future__ import annotations

import os
from pathlib import Path


def trash_roots() -> list[Path]:
    """Directories send2trash may write, without creating them."""
    roots = [Path.home() / ".Trash"]
    data_home = os.environ.get("XDG_DATA_HOME")
    base = Path(data_home) if data_home else Path.home() / ".local" / "share"
    roots.append(base / "Trash" / "files")
    volumes = Path("/Volumes")
    if volumes.is_dir():
        uid = str(os.getuid())
        try:
            mounts = list(volumes.iterdir())
        except OSError:
            mounts = []
        for mount in mounts:
            roots.append(mount / ".Trashes" / uid)
    return roots


def _snapshot(roots: list[Path]) -> set[str]:
    found: set[str] = set()
    for root in roots:
        if not root.is_dir():
            continue
        try:
            with os.scandir(root) as iterator:
                for entry in iterator:
                    found.add(entry.path)
        except OSError:
            continue
    return found


def _send2trash(path: str) -> None:
    from send2trash import send2trash

    send2trash(path)


def move_to_trash(path: Path) -> Path:
    """Move ``path`` to the Trash and return the Trash destination."""
    target = Path(path)
    if target.is_symlink():
        raise OSError(f"refusing to trash a symlink: {target}")
    if not target.exists():
        raise FileNotFoundError(target)
    roots = trash_roots()
    before = _snapshot(roots)
    _send2trash(os.fspath(target))
    after = _snapshot(roots)
    created = [Path(item) for item in after - before]
    if len(created) == 1:
        return created[0]
    name = target.name
    named = [item for item in created if item.name == name or item.name.startswith(name + " ")]
    if len(named) == 1:
        return named[0]
    if len(created) > 1 and named:
        return named[0]
    raise RuntimeError(
        f"moved {target} to the Trash but could not locate the Trash destination"
    )


def restore_from_trash(trash_path: Path, original_path: Path) -> None:
    """Move a trashed item back to ``original_path``.

    ``os.rename`` is a move. The Trash item is left in place when the
    original path is already occupied or the rename cannot be done on this
    volume, so undo never copies-then-deletes user data.
    """
    source = Path(trash_path)
    destination = Path(original_path)
    if source.is_symlink():
        raise OSError(f"refusing to restore a symlink: {source}")
    if not source.exists():
        raise FileNotFoundError(source)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    os.rename(source, destination)
