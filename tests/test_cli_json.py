"""JSON output for the app. Dry-run clean must stay dry until --yes."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from tidy.clean import CleanResult, UndoResult
from tidy.cli import app
from tidy.collect import Candidate, RuleScan
from tidy.journal import summarize_runs
from tidy.project import ProjectPaths
from tidy.report import scan_note
from tidy.rules import Rule

runner = CliRunner()

_CLEAN_KEYS = {
    "ok",
    "command",
    "dry_run",
    "log_file",
    "project_root",
    "rules",
    "movable_count",
    "movable_bytes",
    "movable_size",
    "refused_count",
    "moved_count",
    "run_id",
    "errors",
    "preview",
    "preview_truncated",
}


def _forbid_trash(monkeypatch) -> None:
    def boom(path):
        raise AssertionError(f"send2trash should not be called ({path})")

    monkeypatch.setattr("tidy.trash._send2trash", boom)
    monkeypatch.setattr("send2trash.send2trash", boom)


def _project(tmp_path: Path) -> ProjectPaths:
    (tmp_path / "rules").mkdir()
    data = tmp_path / "data"
    data.mkdir()
    (data / "protect.txt").write_text("# none\n", encoding="utf-8")
    return ProjectPaths(tmp_path)


def test_help_identifies_the_cleanup_cli():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    folded = " ".join(result.stdout.split())
    assert "does not delete files outright" in folded


def test_clean_json_without_yes_is_a_dry_run(monkeypatch):
    seen = {}

    def fake(project, *, yes, now=None, policy=None):
        seen["yes"] = yes
        return CleanResult(scans=[], movable=[], dry_run=not yes)

    _forbid_trash(monkeypatch)
    monkeypatch.setattr("tidy.cli.perform_clean", fake)
    result = runner.invoke(app, ["clean", "--json"])
    assert result.exit_code == 0, result.stdout
    assert seen["yes"] is False
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["command"] == "clean"
    assert payload["dry_run"] is True
    assert payload["run_id"] is None
    assert _CLEAN_KEYS <= set(payload)


def test_clean_text_without_yes_is_a_dry_run(monkeypatch):
    seen = {}

    def fake(project, *, yes, now=None, policy=None):
        seen["yes"] = yes
        return CleanResult(scans=[], movable=[], dry_run=not yes)

    _forbid_trash(monkeypatch)
    monkeypatch.setattr("tidy.cli.perform_clean", fake)
    result = runner.invoke(app, ["clean"])
    assert result.exit_code == 0, result.stdout
    assert seen["yes"] is False
    assert "Dry run" in result.stdout


def test_clean_json_yes_is_explicit(monkeypatch):
    seen = {}

    def fake(project, *, yes, now=None, policy=None):
        seen["yes"] = yes
        return CleanResult(
            scans=[],
            movable=[],
            dry_run=not yes,
            run_id="abc123",
            trashed=[{"original_path": "/tmp/example"}],
        )

    _forbid_trash(monkeypatch)
    monkeypatch.setattr("tidy.cli.perform_clean", fake)
    result = runner.invoke(app, ["clean", "--yes", "--json"])
    assert result.exit_code == 0, result.stdout
    assert seen["yes"] is True
    payload = json.loads(result.stdout)
    assert payload["dry_run"] is False
    assert payload["run_id"] == "abc123"
    assert payload["moved_count"] == 1


def test_scan_json_lists_rules_and_does_not_trash(monkeypatch):
    rule = Rule(
        category="caches",
        id="sample",
        path="~/Library/Caches/sample",
        min_age_days=7,
        safety="Old cache files.",
        needs_full_disk_access=False,
    )
    scan = RuleScan(rule, candidates=[Candidate(rule, Path("/tmp/sample-cache"), 4096, 0.0)])

    def fake_scan(rules, policy, now=None, workers=None):
        return [scan]

    _forbid_trash(monkeypatch)
    monkeypatch.setattr("tidy.collect.scan_rules", fake_scan)
    result = runner.invoke(app, ["scan", "--json"])
    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["command"] == "scan"
    assert payload["rules"][0]["rule"] == "sample"
    assert payload["rules"][0]["bytes"] == 4096
    assert payload["rules"][0]["note"] == "Old cache files."
    assert payload["unique_bytes"] == 4096


def test_unreadable_note_names_the_running_process():
    rule = Rule(
        category="browsers",
        id="safari",
        path="~/Library/Caches/com.apple.Safari",
        min_age_days=7,
        safety="Safari cache.",
        needs_full_disk_access=True,
    )
    note = scan_note(RuleScan(rule, unreadable=2))
    assert note == "some paths were unreadable; grant Full Disk Access to the process running tidy"


def test_runs_json_reads_the_log_and_does_not_trash(tmp_path, monkeypatch):
    project = _project(tmp_path)
    record = {
        "action": "trash",
        "bytes": 3,
        "command": "clean",
        "original_path": "/tmp/example",
        "rule_id": "sample",
        "run_id": "abc123",
        "timestamp": "2026-05-01T12:00:00+00:00",
        "trash_path": "/Users/me/.Trash/example",
        "category": "caches",
    }
    (project.log_file).write_text(json.dumps(record) + "\n", encoding="utf-8")
    monkeypatch.setattr("tidy.cli.discover_project", lambda: project)
    _forbid_trash(monkeypatch)
    result = runner.invoke(app, ["runs", "--json"])
    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["command"] == "runs"
    assert payload["runs"][0]["run_id"] == "abc123"
    assert payload["runs"][0]["items"] == 1
    assert payload["runs"][0]["bytes"] == 3
    assert payload["log_file"].endswith("log.jsonl")


def test_summarize_runs_groups_trash_records_and_sorts_newest_first(tmp_path):
    log = tmp_path / "log.jsonl"
    rows = [
        {
            "action": "trash",
            "bytes": 10,
            "command": "clean",
            "run_id": "aaa",
            "timestamp": "2026-01-01T00:00:01+00:00",
        },
        {
            "action": "trash",
            "bytes": 5,
            "command": "clean",
            "run_id": "aaa",
            "timestamp": "2026-01-01T00:00:00+00:00",
        },
        {
            "action": "restore",
            "bytes": 10,
            "command": "undo",
            "run_id": "aaa",
            "timestamp": "2026-03-01T00:00:00+00:00",
        },
        {
            "action": "trash",
            "bytes": 7,
            "command": "uninstall",
            "run_id": "bbb",
            "timestamp": "2026-02-01T00:00:00+00:00",
        },
    ]
    log.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    runs = summarize_runs(log)
    assert [item["run_id"] for item in runs] == ["bbb", "aaa"]
    aaa = next(item for item in runs if item["run_id"] == "aaa")
    assert aaa["items"] == 2
    assert aaa["bytes"] == 15
    assert aaa["timestamp"] == "2026-01-01T00:00:00+00:00"
    assert summarize_runs(tmp_path / "missing.jsonl") == []


def test_undo_json(monkeypatch, tmp_path):
    project = _project(tmp_path)
    monkeypatch.setattr("tidy.cli.discover_project", lambda: project)
    _forbid_trash(monkeypatch)

    def fake(project, run_id, policy=None):
        assert run_id == "abc123"
        return UndoResult(run_id, restored=[{"original_path": "/Users/me/Library/Caches/x"}])

    monkeypatch.setattr("tidy.cli.perform_undo", fake)
    result = runner.invoke(app, ["undo", "abc123", "--json"])
    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["restored"] == ["/Users/me/Library/Caches/x"]
    assert payload["restored_count"] == 1


def test_big_json_on_an_empty_folder_lists_nothing(tmp_path, monkeypatch):
    _forbid_trash(monkeypatch)
    result = runner.invoke(
        app,
        ["big", "--root", str(tmp_path), "--over", "1B", "--older", "0d", "--json"],
    )
    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["command"] == "big"
    assert payload["ok"] is True
    assert payload["files"] == []


def test_dupes_json_on_an_empty_folder_lists_nothing(tmp_path, monkeypatch):
    _forbid_trash(monkeypatch)
    result = runner.invoke(app, ["dupes", str(tmp_path), "--json"])
    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["command"] == "dupes"
    assert payload["groups"] == []


def test_big_json_error_is_json(tmp_path):
    missing = tmp_path / "missing"
    result = runner.invoke(app, ["big", "--root", str(missing), "--json"])
    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"]
