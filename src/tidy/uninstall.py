"""Find an app's Library leftovers and move a group to the Trash on confirm."""

from __future__ import annotations

import os
import plistlib
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from tidy.journal import append_record, new_run_id, utc_now
from tidy.project import ProjectPaths
from tidy.safety import ProtectedPathError, SafetyPolicy
from tidy.trash import move_to_trash
from tidy.walk import walk_files

_BUNDLE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,200}\Z")
_LIBRARY_GROUPS = (
    "Application Support",
    "Caches",
    "Preferences",
    "Containers",
    "LaunchAgents",
)


@dataclass
class LeftoverGroup:
    name: str
    paths: list[Path]
    size: int
    unreadable: int = 0


@dataclass
class UninstallPlan:
    app: Path
    bundle_id: str
    groups: list[LeftoverGroup] = field(default_factory=list)


@dataclass
class UninstallResult:
    plan: UninstallPlan
    dry_run: bool
    trashed: list[dict] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    run_id: str | None = None


def read_bundle_id(app: Path) -> str:
    info = Path(app) / "Contents" / "Info.plist"
    if not info.is_file():
        raise FileNotFoundError(f"{app} has no Contents/Info.plist")
    with info.open("rb") as handle:
        payload = plistlib.load(handle)
    if not isinstance(payload, dict):
        raise ValueError(f"{info} is not a plist dictionary")
    bundle_id = payload.get("CFBundleIdentifier")
    if not isinstance(bundle_id, str) or _BUNDLE_ID.fullmatch(bundle_id) is None:
        raise ValueError(f"unexpected bundle id in {info}")
    return bundle_id


def find_leftovers(app: Path, policy: SafetyPolicy) -> UninstallPlan:
    """Leftovers under ~/Library keyed by the app's bundle id.

    Matches are exact directory names or exact preference filenames. The
    .app bundle itself is not included.
    """
    bundle = policy.ensure_safe(app)
    bundle_id = read_bundle_id(bundle)
    library = policy.home / "Library"
    groups: list[LeftoverGroup] = []
    mapping = {
        "Application Support": _exact_child(library / "Application Support", bundle_id),
        "Caches": _exact_child(library / "Caches", bundle_id),
        "Preferences": _preference_files(library / "Preferences", bundle_id),
        "Containers": _exact_child(library / "Containers", bundle_id),
        "LaunchAgents": _launch_agents(library / "LaunchAgents", bundle_id, bundle),
    }
    for name in _LIBRARY_GROUPS:
        paths = [path for path in mapping[name] if _is_leftover(path, bundle_id, policy)]
        if not paths:
            continue
        size = 0
        unreadable = 0
        for path in paths:
            item_size, errors = _measure(path, policy)
            size += item_size
            unreadable += errors
        groups.append(LeftoverGroup(name, paths, size, unreadable))
    return UninstallPlan(bundle, bundle_id, groups)


def perform_uninstall(
    app: Path,
    project: ProjectPaths,
    policy: SafetyPolicy,
    *,
    dry_run: bool,
    confirm: Callable[[str], bool],
) -> UninstallResult:
    plan = find_leftovers(app, policy)
    result = UninstallResult(plan, dry_run=dry_run)
    if dry_run or not plan.groups:
        return result
    run_id = new_run_id()
    result.run_id = run_id
    for group in plan.groups:
        prompt = (
            f"Move {group.name} ({len(group.paths)} path(s), {group.size} bytes) to the Trash?"
        )
        if not confirm(prompt):
            result.skipped.append(group.name)
            continue
        for path in group.paths:
            try:
                safe = policy.ensure_deletable(path)
            except (OSError, ProtectedPathError) as exc:
                result.errors.append(f"{path}: {exc}")
                continue
            if not _is_leftover(safe, plan.bundle_id, policy):
                result.errors.append(f"refusing path outside the leftover set: {safe}")
                continue
            if safe.is_symlink() or not safe.exists():
                result.errors.append(f"skipped {safe}")
                continue
            item_size, _errors = _measure(safe, policy)
            try:
                trash_path = move_to_trash(safe)
            except (OSError, RuntimeError) as exc:
                result.errors.append(f"{safe}: {exc}")
                continue
            record = {
                "action": "trash",
                "bytes": item_size,
                "category": "uninstall",
                "command": "uninstall",
                "original_path": os.fspath(safe),
                "rule_id": plan.bundle_id,
                "run_id": run_id,
                "timestamp": utc_now(),
                "trash_path": os.fspath(trash_path),
            }
            append_record(project.log_file, record)
            result.trashed.append(record)
    return result


def _exact_child(parent: Path, name: str) -> list[Path]:
    candidate = parent / name
    if candidate.exists() and not candidate.is_symlink():
        return [candidate]
    return []


def _is_host_preference(name: str, bundle_id: str) -> bool:
    """True for ``<bundle-id>.<host-uuid>.plist``.

    The host part is not allowed to contain another dot, so a file for
    ``com.example.Other`` is not treated as a leftover of ``com.example``.
    """
    if not name.endswith(".plist"):
        return False
    stem = name[: -len(".plist")]
    prefix = bundle_id + "."
    if not stem.startswith(prefix):
        return False
    host = stem[len(prefix) :]
    return bool(host) and "." not in host


def _preference_files(preferences: Path, bundle_id: str) -> list[Path]:
    found: list[Path] = []
    exact = preferences / f"{bundle_id}.plist"
    if exact.is_file() and not exact.is_symlink():
        found.append(exact)
    by_host = preferences / "ByHost"
    if by_host.is_dir():
        for path in sorted(by_host.glob("*.plist")):
            if path.is_symlink() or not path.is_file():
                continue
            if _is_host_preference(path.name, bundle_id):
                found.append(path)
    return found


def _launch_agents(folder: Path, bundle_id: str, app: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    matched: list[Path] = []
    app_resolved = app.resolve(strict=False)
    for plist in sorted(folder.glob("*.plist")):
        if plist.is_symlink() or not plist.is_file():
            continue
        try:
            with plist.open("rb") as handle:
                data = plistlib.load(handle)
        except (OSError, plistlib.InvalidFileException):
            continue
        if not isinstance(data, dict):
            continue
        label = str(data.get("Label") or "")
        # Exact label only. A prefix match would treat com.apple.Safari as a
        # leftover of an app whose id is com.apple.
        label_match = label == bundle_id
        program_match = False
        programs: list[str] = []
        program = data.get("Program")
        if isinstance(program, str):
            programs.append(program)
        arguments = data.get("ProgramArguments")
        if isinstance(arguments, list):
            programs.extend(str(item) for item in arguments if isinstance(item, str))
        for program_path in programs:
            resolved = Path(program_path).expanduser().resolve(strict=False)
            try:
                resolved.relative_to(app_resolved)
            except ValueError:
                if resolved != app_resolved:
                    continue
            program_match = True
            break
        if label_match or program_match:
            matched.append(plist)
    return matched


def _is_leftover(path: Path, bundle_id: str, policy: SafetyPolicy) -> bool:
    if path.is_symlink() or policy.is_protected(path):
        return False
    library = (policy.home / "Library").resolve(strict=False)
    resolved = path.resolve(strict=False)
    try:
        relative = resolved.relative_to(library)
    except ValueError:
        return False
    if not relative.parts or relative.parts[0] not in _LIBRARY_GROUPS:
        return False
    group = relative.parts[0]
    if group == "LaunchAgents":
        return len(relative.parts) == 2 and relative.parts[1].endswith(".plist")
    if group == "Preferences":
        if len(relative.parts) == 2:
            return relative.parts[1] == f"{bundle_id}.plist"
        if len(relative.parts) == 3 and relative.parts[1] == "ByHost":
            return _is_host_preference(relative.parts[2], bundle_id)
        return False
    return len(relative.parts) >= 2 and relative.parts[1] == bundle_id


def _measure(path: Path, policy: SafetyPolicy) -> tuple[int, int]:
    if path.is_symlink():
        return 0, 0
    if path.is_file():
        try:
            return path.stat().st_size, 0
        except OSError:
            return 0, 1
    walked = walk_files(path, skip_dir=policy.is_protected)
    size = sum(item.size for item in walked.files if not policy.is_protected(item.path))
    return size, walked.unreadable
