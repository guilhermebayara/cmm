"""Group identical files by size, a partial hash, then full SHA-256."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from tidy.safety import SafetyPolicy
from tidy.walk import walk_files

_PARTIAL = 64 * 1024


@dataclass(frozen=True)
class DupeGroup:
    digest: str
    size: int
    paths: tuple[Path, ...]


def find_duplicates(
    folder: Path,
    policy: SafetyPolicy,
    *,
    workers: int | None = None,
) -> list[DupeGroup]:
    """Return groups of identical files under ``folder``.

    The folder itself must not be a protected path. Protected children are
    not read. Zero-byte files are ignored.
    """
    root = policy.ensure_safe(folder)
    if not root.is_dir():
        raise FileNotFoundError(root)
    walked = walk_files(root, skip_dir=policy.is_protected, workers=workers)
    by_size: dict[int, list[Path]] = defaultdict(list)
    for item in walked.files:
        if item.size <= 0 or policy.is_protected(item.path):
            continue
        by_size[item.size].append(item.path)

    groups: list[DupeGroup] = []
    for size, paths in by_size.items():
        if len(paths) < 2:
            continue
        by_partial: dict[str, list[Path]] = defaultdict(list)
        for path in paths:
            try:
                by_partial[_hash(path, limit=_PARTIAL)].append(path)
            except OSError:
                continue
        for partial_paths in by_partial.values():
            if len(partial_paths) < 2:
                continue
            by_full: dict[str, list[Path]] = defaultdict(list)
            for path in partial_paths:
                try:
                    by_full[_hash(path, limit=None)].append(path)
                except OSError:
                    continue
            for digest, same in by_full.items():
                if len(same) < 2:
                    continue
                groups.append(DupeGroup(digest, size, tuple(sorted(same, key=str))))
    groups.sort(key=lambda group: (-group.size, group.digest))
    return groups


def _hash(path: Path, *, limit: int | None) -> str:
    digest = hashlib.sha256()
    remaining = limit
    with path.open("rb") as handle:
        while True:
            if remaining is not None and remaining <= 0:
                break
            chunk_size = 1024 * 1024 if remaining is None else min(1024 * 1024, remaining)
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
            if remaining is not None:
                remaining -= len(chunk)
    return digest.hexdigest()
