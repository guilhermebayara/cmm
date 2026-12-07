"""JSON payloads for the CLI. Printing these does not move or delete files."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from tidy.clean import CleanResult, UndoResult
from tidy.collect import RuleScan, dedupe
from tidy.dupes import DupeGroup
from tidy.project import ProjectPaths
from tidy.quantities import format_size
from tidy.walk import FoundFile

_PREVIEW_LIMIT = 30
_PATH_CAP = 32


def emit_json(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def display_timestamp(value: str | float) -> str:
    """Format an instant in America/Sao_Paulo, matching the CLI tables."""
    zone = _zone()
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=zone).strftime("%Y-%m-%d %H:%M %Z")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(zone).strftime("%Y-%m-%d %H:%M %Z")


def scan_note(item: RuleScan) -> str:
    if item.skipped_reason:
        return f"skipped: {item.skipped_reason}"
    if item.missing:
        return "path is not present"
    if item.unreadable and item.rule.needs_full_disk_access:
        return "some paths were unreadable; grant Full Disk Access to the process running tidy"
    if item.unreadable:
        return f"{item.unreadable} path(s) were unreadable"
    return item.rule.safety


def scan_payload(scans: list[RuleScan], project: ProjectPaths) -> dict:
    unique_candidates = dedupe(
        [candidate for item in scans for candidate in item.candidates]
    )
    unique = sum(candidate.size for candidate in unique_candidates)
    return {
        "ok": True,
        "command": "scan",
        "log_file": os.fspath(project.log_file),
        "project_root": os.fspath(project.root),
        "rules": [_scan_row(item) for item in scans],
        "unique_bytes": unique,
        "unique_size": format_size(unique),
    }


def clean_payload(result: CleanResult, project: ProjectPaths) -> dict:
    rows = []
    for item in result.scans:
        if item.skipped_reason or (not item.candidates and item.missing):
            continue
        rows.append(
            {
                "category": item.rule.category,
                "rule": item.rule.id,
                "items": len(item.candidates),
                "bytes": item.size,
                "size": format_size(item.size),
            }
        )
    preview = [
        {
            "path": os.fspath(candidate.path),
            "bytes": candidate.size,
            "size": format_size(candidate.size),
            "rule": candidate.rule.id,
            "category": candidate.rule.category,
        }
        for candidate in result.movable[:_PREVIEW_LIMIT]
    ]
    movable_bytes = sum(candidate.size for candidate in result.movable)
    return {
        "ok": not result.errors,
        "command": "clean",
        "dry_run": result.dry_run,
        "log_file": os.fspath(project.log_file),
        "project_root": os.fspath(project.root),
        "rules": rows,
        "movable_count": len(result.movable),
        "movable_bytes": movable_bytes,
        "movable_size": format_size(movable_bytes),
        "refused_count": len(result.refused),
        "moved_count": len(result.trashed),
        "run_id": result.run_id,
        "errors": list(result.errors),
        "preview": preview,
        "preview_truncated": len(result.movable) > _PREVIEW_LIMIT,
    }


def undo_payload(result: UndoResult, project: ProjectPaths) -> dict:
    restored = [str(record.get("original_path") or "") for record in result.restored]
    return {
        "ok": not result.errors and bool(result.restored),
        "command": "undo",
        "run_id": result.run_id,
        "log_file": os.fspath(project.log_file),
        "restored": restored,
        "restored_count": len(result.restored),
        "errors": list(result.errors),
    }


def runs_payload(project: ProjectPaths, summaries: list[dict]) -> dict:
    rows = []
    for item in summaries:
        rows.append(
            {
                "run_id": item["run_id"],
                "timestamp": item["timestamp"],
                "timestamp_display": display_timestamp(item["timestamp"]) if item["timestamp"] else "",
                "command": item["command"],
                "items": item["items"],
                "bytes": item["bytes"],
                "size": format_size(int(item["bytes"])),
            }
        )
    return {
        "ok": True,
        "command": "runs",
        "log_file": os.fspath(project.log_file),
        "project_root": os.fspath(project.root),
        "runs": rows,
    }


def big_payload(*, over: str, older: str, root: Path, shown: list[FoundFile], total: int) -> dict:
    return {
        "ok": True,
        "command": "big",
        "over": over,
        "older": older,
        "root": os.fspath(root),
        "shown": len(shown),
        "total": total,
        "truncated": total > len(shown),
        "files": [
            {
                "bytes": item.size,
                "size": format_size(item.size),
                "modified": display_timestamp(item.mtime),
                "path": os.fspath(item.path),
            }
            for item in shown
        ],
    }


def dupes_payload(folder: Path, groups: list[DupeGroup]) -> dict:
    rows = []
    for index, group in enumerate(groups, start=1):
        paths = [os.fspath(path) for path in group.paths[:_PATH_CAP]]
        rows.append(
            {
                "index": index,
                "bytes": group.size,
                "size": format_size(group.size),
                "digest": group.digest,
                "copies": len(group.paths),
                "paths": paths,
                "paths_truncated": len(group.paths) > _PATH_CAP,
            }
        )
    return {
        "ok": True,
        "command": "dupes",
        "folder": os.fspath(folder),
        "groups": rows,
    }


def _scan_row(item: RuleScan) -> dict:
    return {
        "category": item.rule.category,
        "rule": item.rule.id,
        "items": len(item.candidates),
        "bytes": item.size,
        "size": format_size(item.size),
        "needs_full_disk_access": item.rule.needs_full_disk_access,
        "note": scan_note(item),
        "missing": item.missing,
        "unreadable": item.unreadable,
        "skipped": item.skipped_reason,
    }


def _zone() -> tzinfo:
    try:
        return ZoneInfo("America/Sao_Paulo")
    except ZoneInfoNotFoundError:
        return timezone.utc
