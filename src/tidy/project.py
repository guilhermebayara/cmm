"""Locate ``./rules`` and ``./data`` for an editable install or a checkout."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ProjectPaths:
    root: Path

    @property
    def rules_dir(self) -> Path:
        return self.root / "rules"

    @property
    def protect_file(self) -> Path:
        return self.root / "data" / "protect.txt"

    @property
    def log_file(self) -> Path:
        return self.root / "data" / "log.jsonl"


def package_project_root() -> Path:
    # src/tidy/project.py -> repository root
    return Path(__file__).resolve().parents[2]


def _looks_like_project(path: Path) -> bool:
    return (path / "rules").is_dir() and (path / "data" / "protect.txt").is_file()


def discover_project(start: Path | None = None) -> ProjectPaths:
    """Find the project that holds ``./rules`` and ``./data/protect.txt``.

    Search the working directory and its parents first, then the checkout
    that contains this package (the layout used by ``pip install -e .``).
    """
    origin = (start or Path.cwd()).resolve()
    for candidate in (origin, *origin.parents):
        if _looks_like_project(candidate):
            return ProjectPaths(candidate)
    packaged = package_project_root()
    if _looks_like_project(packaged):
        return ProjectPaths(packaged)
    raise SystemExit(
        "Could not find ./rules and ./data/protect.txt.\n"
        "Run tidy from the tidy project directory."
    )
