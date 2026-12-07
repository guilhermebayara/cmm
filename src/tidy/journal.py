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
