"""Dry-run planning and Trash moves for ``tidy clean`` and ``tidy undo``."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from tidy.collect import Candidate, RuleScan, dedupe, scan_rules
from tidy.journal import append_record, new_run_id, records_for_run, utc_now
from tidy.project import ProjectPaths
from tidy.rules import load_rules
from tidy.safety import ProtectedPathError, SafetyPolicy, load_policy
from tidy.trash import move_to_trash, restore_from_trash


@dataclass
class CleanResult:
    scans: list[RuleScan]
    movable: list[Candidate]
    refused: list[Candidate] = field(default_factory=list)
    trashed: list[dict] = field(default_factory=list)
    run_id: str | None = None
    dry_run: bool = True
    errors: list[str] = field(default_factory=list)


@dataclass
class UndoResult:
    run_id: str
    restored: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def perform_clean(
    project: ProjectPaths,
    *,
    yes: bool,
    now: float | None = None,
    policy: SafetyPolicy | None = None,
) -> CleanResult:
    """Plan a clean. Move files only when ``yes`` is true.

    The dry-run path returns before ``move_to_trash``, so send2trash is not
    called unless the user passed ``--yes``.
    """
    active = policy or load_policy(protect_file=project.protect_file)
    rules = load_rules(project.rules_dir)
    scans = scan_rules(rules, active, now=now)
    candidates = dedupe([candidate for scan in scans for candidate in scan.candidates])
    movable: list[Candidate] = []
    refused: list[Candidate] = []
    for candidate in candidates:
        if not _can_trash(candidate.path, active):
            refused.append(candidate)
            continue
        movable.append(candidate)
    if not yes:
        return CleanResult(scans, movable, refused, dry_run=True)

    run_id = new_run_id()
    trashed: list[dict] = []
    errors: list[str] = []
    for candidate in movable:
        try:
            safe = active.ensure_deletable(candidate.path)
        except ProtectedPathError as exc:
            refused.append(candidate)
            errors.append(str(exc))
            continue
        if safe.is_symlink() or not safe.exists():
            errors.append(f"skipped {safe}")
            continue
        try:
            trash_path = move_to_trash(safe)
        except (OSError, RuntimeError) as exc:
            errors.append(f"{safe}: {exc}")
            continue
        record = {
            "action": "trash",
            "bytes": candidate.size,
            "category": candidate.rule.category,
            "command": "clean",
            "original_path": os.fspath(safe),
            "rule_id": candidate.rule.id,
            "run_id": run_id,
            "timestamp": utc_now(),
            "trash_path": os.fspath(trash_path),
        }
        append_record(project.log_file, record)
        trashed.append(record)
    return CleanResult(
        scans,
        movable,
        refused,
        trashed=trashed,
        run_id=run_id,
        dry_run=False,
        errors=errors,
    )


def perform_undo(project: ProjectPaths, run_id: str, *, policy: SafetyPolicy | None = None) -> UndoResult:
    active = policy or load_policy(protect_file=project.protect_file)
    records = records_for_run(project.log_file, run_id, action="trash")
    result = UndoResult(run_id)
    if not records:
        result.errors.append(f"no Trash records for run {run_id}")
        return result
    for record in reversed(records):
        original = Path(str(record.get("original_path") or ""))
        trashed = Path(str(record.get("trash_path") or ""))
        if not original.is_absolute() or not trashed.is_absolute():
            result.errors.append(f"record for {original or trashed} is missing a path")
            continue
        try:
            destination = active.ensure_deletable(original)
        except ProtectedPathError as exc:
            # Documents and Desktop are protected, but a file that was moved
            # from there should still be allowed back. Only refuse system and
            # other-user destinations.
            if _undo_destination_forbidden(original, active):
                result.errors.append(str(exc))
                continue
            destination = original
        if not _trash_path_is_in_trash(trashed):
            result.errors.append(f"refusing to restore from outside the Trash: {trashed}")
            continue
        try:
            restore_from_trash(trashed, destination)
        except FileNotFoundError:
            result.errors.append(f"not in Trash anymore: {trashed}")
            continue
        except (OSError, FileExistsError) as exc:
            result.errors.append(f"{destination}: {exc}")
            continue
        restored = {
            "action": "restore",
            "bytes": record.get("bytes", 0),
            "category": record.get("category", ""),
            "command": "undo",
            "original_path": os.fspath(destination),
            "rule_id": record.get("rule_id", ""),
            "run_id": run_id,
            "timestamp": utc_now(),
            "trash_path": os.fspath(trashed),
        }
        append_record(project.log_file, restored)
        result.restored.append(restored)
    return result


def _can_trash(path: Path, policy: SafetyPolicy) -> bool:
    try:
        safe = policy.ensure_deletable(path)
    except ProtectedPathError:
        return False
    if safe.is_symlink():
        return False
    return True


def _undo_destination_forbidden(path: Path, policy: SafetyPolicy) -> bool:
    """True when undo must not recreate ``path``.

    ``ensure_deletable`` also blocks Documents, Desktop, and protect.txt.
    Undo is allowed to put a file back in those personal folders, because
    they are inside the user's home. It is not allowed to write outside that
    home, which covers /System, /Library, and every other account.
    """
    from tidy.safety import contains, resolve_path

    resolved = resolve_path(path)
    if contains(Path("/System"), resolved) or contains(Path("/Library"), resolved):
        return True
    return not contains(policy.home, resolved)


def _trash_path_is_in_trash(path: Path) -> bool:
    parts = path.parts
    if ".Trash" in parts:
        return True
    if "Trash" in parts and "files" in parts:
        return True
    if ".Trashes" in parts:
        return True
    return False
