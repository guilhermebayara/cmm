"""Append-only Trash journal at ``./data/log.jsonl``."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

TRASH_FIELDS = (
    "action",
    "bytes",
    "category",
    "command",
    "original_path",
    "rule_id",
    "run_id",
    "timestamp",
    "trash_path",
)


def new_run_id() -> str:
    return uuid.uuid4().hex


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def append_record(log_file: Path, record: dict) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, sort_keys=True)
    with log_file.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
        handle.flush()


def read_records(log_file: Path) -> list[dict]:
    if not log_file.is_file():
        return []
    records: list[dict] = []
    for line_number, raw in enumerate(log_file.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{log_file}:{line_number} is not JSON") from exc
        if not isinstance(payload, dict):
            raise ValueError(f"{log_file}:{line_number} is not an object")
        records.append(payload)
    return records


def records_for_run(log_file: Path, run_id: str, *, action: str = "trash") -> list[dict]:
    return [
        record
        for record in read_records(log_file)
        if record.get("run_id") == run_id and record.get("action") == action
    ]


def summarize_runs(log_file: Path) -> list[dict]:
    """Group Trash records by run id. Does not move or delete files.

    Each summary uses the earliest timestamp in the run. Restore lines are
    ignored so a later undo does not hide the run that created them.
    """
    grouped: dict[str, dict] = {}
    for record in read_records(log_file):
        if record.get("action") != "trash":
            continue
        run_id = record.get("run_id")
        if not isinstance(run_id, str) or not run_id:
            continue
        bucket = grouped.get(run_id)
        if bucket is None:
            bucket = {
                "run_id": run_id,
                "timestamp": str(record.get("timestamp") or ""),
                "command": str(record.get("command") or ""),
                "items": 0,
                "bytes": 0,
            }
            grouped[run_id] = bucket
        bucket["items"] += 1
        try:
            bucket["bytes"] += int(record.get("bytes") or 0)
        except (TypeError, ValueError):
            pass
        stamp = str(record.get("timestamp") or "")
        if stamp and (not bucket["timestamp"] or stamp < bucket["timestamp"]):
            bucket["timestamp"] = stamp
    runs = list(grouped.values())
    runs.sort(key=lambda item: item["timestamp"], reverse=True)
    return runs
