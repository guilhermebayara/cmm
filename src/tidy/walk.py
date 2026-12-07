"""Parallel ``os.scandir`` walk. Symlinks are never followed."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class FoundFile:
    path: Path
    size: int
    mtime: float


@dataclass
class WalkResult:
    files: list[FoundFile]
    unreadable: int


def walk_files(
    root: Path,
    skip_dir: Callable[[Path], bool] | None = None,
    workers: int | None = None,
) -> WalkResult:
    """Walk ``root`` with a pool of ``os.scandir`` workers.

    Directories for which ``skip_dir`` returns true are not entered. Symlinks
    are skipped so a link cannot pull the walk into a protected tree.
    """
    should_skip = skip_dir or (lambda _path: False)
    root = Path(root)
    if should_skip(root):
        return WalkResult([], 0)
    try:
        if root.is_symlink():
            return WalkResult([], 0)
        if root.is_file():
            stat = root.stat()
            return WalkResult([FoundFile(root, stat.st_size, stat.st_mtime)], 0)
        if not root.is_dir():
            return WalkResult([], 0)
    except OSError:
        return WalkResult([], 1)

    files: list[FoundFile] = []
    unreadable = 0
    lock = threading.Lock()
    cond = threading.Condition()
    queue: list[Path] = [root]
    pending = 1

    def consume(directory: Path) -> tuple[list[Path], list[FoundFile], int]:
        subdirs: list[Path] = []
        found: list[FoundFile] = []
        errors = 0
        try:
            iterator = os.scandir(directory)
        except OSError:
            return [], [], 1
        with iterator:
            for entry in iterator:
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        child = Path(entry.path)
                        if should_skip(child):
                            continue
                        subdirs.append(child)
                        continue
                    if entry.is_file(follow_symlinks=False):
                        stat = entry.stat(follow_symlinks=False)
                        found.append(FoundFile(Path(entry.path), stat.st_size, stat.st_mtime))
                except OSError:
                    errors += 1
        return subdirs, found, errors

    def worker() -> None:
        nonlocal pending, unreadable
        while True:
            with cond:
                while not queue and pending > 0:
                    cond.wait()
                if pending == 0 and not queue:
                    return
                directory = queue.pop()
            try:
                subdirs, found, errors = consume(directory)
            except Exception:
                subdirs, found, errors = [], [], 1
            with lock:
                files.extend(found)
                unreadable += errors
            with cond:
                pending -= 1
                if subdirs:
                    queue.extend(subdirs)
                    pending += len(subdirs)
                cond.notify_all()

    count = workers if workers is not None else min(8, os.cpu_count() or 4)
    count = max(1, count)
    threads = [
        threading.Thread(target=worker, name=f"tidy-walk-{index}", daemon=True)
        for index in range(count)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return WalkResult(files, unreadable)
