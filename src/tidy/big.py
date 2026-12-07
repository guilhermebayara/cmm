"""Large files that have not been modified recently. Never deletes."""

from __future__ import annotations

import time
from pathlib import Path

from tidy.collect import is_old
from tidy.safety import SafetyPolicy
from tidy.walk import FoundFile, walk_files


def find_large(
    root: Path,
    policy: SafetyPolicy,
    *,
    min_bytes: int,
    min_age_days: float,
    now: float | None = None,
    workers: int | None = None,
) -> list[FoundFile]:
    """Files under ``root`` at least ``min_bytes`` and ``min_age_days`` old.

    Age is the time since the file's last modification. Protected directories
    are not entered. Photos libraries are not walked.
    """
    if min_bytes < 0:
        raise ValueError("size threshold must be zero or greater")
    if min_age_days < 0:
        raise ValueError("age threshold must be zero or greater")
    start = policy.ensure_safe(root)
    if not start.exists():
        raise FileNotFoundError(start)
    if start.is_file():
        raise NotADirectoryError(start)

    def skip(path: Path) -> bool:
        if path.name.endswith(".photoslibrary"):
            return True
        return policy.is_protected(path)

    walked = walk_files(start, skip_dir=skip, workers=workers)
    moment = time.time() if now is None else now
    found = [
        item
        for item in walked.files
        if item.size >= min_bytes
        and is_old(item.mtime, min_age_days, moment)
        and not policy.is_protected(item.path)
    ]
    found.sort(key=lambda item: (-item.size, str(item.path)))
    return found
