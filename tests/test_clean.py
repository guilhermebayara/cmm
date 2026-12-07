"""Dry-run clean must not call send2trash. Undo depends on the log shape."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tidy.clean import perform_clean, perform_undo
from tidy.collect import scan_rules
from tidy.project import ProjectPaths
from tidy.rules import load_rules
from tidy.safety import load_policy
from tidy.trash import move_to_trash, restore_from_trash
from tests.conftest import ROOT


def _project(root: Path, rule_path: Path, *, min_age_days: int = 1) -> ProjectPaths:
    rules = root / "rules"
    rules.mkdir(parents=True)
    text = f"""category: caches
rules:
  - id: sample
    path: "{rule_path}"
    min_age_days: {min_age_days}
    safety: Test cache files.
    needs_full_disk_access: false
"""
    (rules / "caches.yaml").write_text(text, encoding="utf-8")
    data = root / "data"
    data.mkdir()
    (data / "protect.txt").write_text("# none\n", encoding="utf-8")
    return ProjectPaths(root)


def _age(path: Path, days: float) -> None:
    stamp = path.stat().st_mtime - (days * 86400)
    os.utime(path, (stamp, stamp))


def _forbid_send2trash(monkeypatch) -> None:
    def boom(path):
        raise AssertionError(f"send2trash should not be called ({path})")

    monkeypatch.setattr("tidy.trash._send2trash", boom)
    monkeypatch.setattr("send2trash.send2trash", boom)


def test_dry_run_clean_does_not_call_send2trash(tmp_path, monkeypatch):
    home = tmp_path / "home"
    cache = home / "Library" / "Caches"
    cache.mkdir(parents=True)
    old = cache / "old.bin"
    old.write_bytes(b"old")
    _age(old, 30)
    fresh = cache / "fresh.bin"
    fresh.write_bytes(b"new")
    project = _project(tmp_path / "proj", cache)
    policy = load_policy(home, project.protect_file)
    _forbid_send2trash(monkeypatch)

    result = perform_clean(project, yes=False, policy=policy)

    assert result.dry_run is True
    assert result.trashed == []
    assert [candidate.path for candidate in result.movable] == [old.resolve()]
    assert old.read_bytes() == b"old"
    assert fresh.read_bytes() == b"new"
    assert not project.log_file.exists()


def test_clean_refuses_protected_candidates(tmp_path, monkeypatch):
    home = tmp_path / "home"
    documents = home / "Documents"
    documents.mkdir(parents=True)
    secret = documents / "taxes.txt"
    secret.write_text("keep", encoding="utf-8")
    _age(secret, 400)
    cache = home / "Library" / "Caches"
    cache.mkdir(parents=True)
    listed = cache / "listed.bin"
    listed.write_bytes(b"listed")
    _age(listed, 30)
    allowed = cache / "allowed.bin"
    allowed.write_bytes(b"ok")
    _age(allowed, 30)
    project = _project(tmp_path / "proj", cache, min_age_days=7)
    project.protect_file.write_text(f"{listed.resolve()}\n", encoding="utf-8")
    policy = load_policy(home, project.protect_file)
    _forbid_send2trash(monkeypatch)

    documents_project = _project(tmp_path / "docs-proj", documents, min_age_days=1)
    refused = perform_clean(documents_project, yes=True, policy=policy)
    assert refused.movable == []
    assert refused.trashed == []
    assert secret.read_text(encoding="utf-8") == "keep"

    preview = perform_clean(project, yes=False, policy=policy)
    assert [candidate.path for candidate in preview.movable] == [allowed.resolve()]
    assert listed.read_bytes() == b"listed"


def test_undo_log_shape_and_restore(tmp_path, monkeypatch):
    home = tmp_path / "home"
    cache = home / "Library" / "Caches" / "sample"
    cache.mkdir(parents=True)
    target = cache / "old.bin"
    payload = b"restore-me"
    target.write_bytes(payload)
    _age(target, 40)
    project = _project(tmp_path / "proj", cache, min_age_days=7)
    policy = load_policy(home, project.protect_file)
    trash = tmp_path / "Trash" / "files"
    trash.mkdir(parents=True)
    calls: list[str] = []

    def fake_send2trash(path: str) -> None:
        calls.append(path)
        destination = trash / Path(path).name
        os.rename(path, destination)

    monkeypatch.setattr("tidy.trash.trash_roots", lambda: [trash])
    monkeypatch.setattr("send2trash.send2trash", fake_send2trash)

    result = perform_clean(project, yes=True, policy=policy)

    assert calls == [str(target.resolve())]
    assert result.dry_run is False
    assert result.run_id
    assert len(result.trashed) == 1
    lines = project.log_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    record = result.trashed[0]
    required = {"run_id", "timestamp", "action", "original_path", "trash_path"}
    assert required <= set(record)
    assert record["action"] == "trash"
    assert record["command"] == "clean"
    assert record["run_id"] == result.run_id
    assert record["original_path"] == str(target.resolve())
    assert record["trash_path"] == str(trash / "old.bin")
    assert Path(record["trash_path"]).is_file()
    assert not target.exists()

    undo = perform_undo(project, result.run_id, policy=policy)
    assert undo.errors == []
    assert target.read_bytes() == payload
    assert not Path(record["trash_path"]).exists()
    restored = [
        line
        for line in project.log_file.read_text(encoding="utf-8").splitlines()
        if '"action": "restore"' in line or '"action":"restore"' in line
    ]
    assert len(restored) == 1


def test_real_send2trash_roundtrip(tmp_path):
    source = tmp_path / "roundtrip.txt"
    source.write_text("round", encoding="utf-8")
    destination = move_to_trash(source)
    try:
        assert source.exists() is False
        assert destination.is_file()
        assert destination.read_text(encoding="utf-8") == "round"
        restore_from_trash(destination, source)
        assert source.read_text(encoding="utf-8") == "round"
        assert destination.exists() is False
    finally:
        if not source.exists() and destination.exists():
            restore_from_trash(destination, source)
        info_dir = destination.parent.parent / "info"
        if info_dir.is_dir():
            for sidecar in info_dir.glob(destination.name + "*.trashinfo"):
                sidecar.unlink()


def test_move_to_trash_returns_destination(tmp_path, monkeypatch):
    trash = tmp_path / "Trash" / "files"
    trash.mkdir(parents=True)
    source = tmp_path / "note.txt"
    source.write_text("x", encoding="utf-8")
    monkeypatch.setattr("tidy.trash.trash_roots", lambda: [trash])

    def fake_send2trash(path: str) -> None:
        os.rename(path, trash / Path(path).name)

    monkeypatch.setattr("send2trash.send2trash", fake_send2trash)
    destination = move_to_trash(source)
    assert destination == trash / "note.txt"
    assert destination.read_text(encoding="utf-8") == "x"


def test_shipped_rules_scan_does_not_trash(monkeypatch):
    def boom(path):
        raise AssertionError(path)

    monkeypatch.setattr("tidy.trash._send2trash", boom)
    project = ProjectPaths(ROOT)
    policy = load_policy(Path.home(), project.protect_file)
    scans = scan_rules(load_rules(project.rules_dir), policy)
    assert {scan.rule.category for scan in scans} == {
        "caches",
        "logs",
        "xcode",
        "package-managers",
        "browsers",
        "ios-backups",
    }
    assert all(scan.skipped_reason is None for scan in scans)


def test_undo_restores_documents_and_refuses_system_paths(tmp_path):
    home = tmp_path / "home"
    documents = home / "Documents"
    documents.mkdir(parents=True)
    project = _project(tmp_path / "proj", home / "Library" / "Caches")
    policy = load_policy(home, project.protect_file)
    trash = tmp_path / "Trash" / "files"
    trash.mkdir(parents=True)
    personal = trash / "notes.txt"
    personal.write_text("notes", encoding="utf-8")
    system = trash / "system.txt"
    system.write_text("system", encoding="utf-8")
    original = documents / "notes.txt"
    from tidy.journal import append_record

    append_record(
        project.log_file,
        {
            "action": "trash",
            "bytes": 5,
            "category": "caches",
            "command": "clean",
            "original_path": str(original),
            "rule_id": "sample",
            "run_id": "run-docs",
            "timestamp": "2026-12-07T00:00:00+00:00",
            "trash_path": str(personal),
        },
    )
    append_record(
        project.log_file,
        {
            "action": "trash",
            "bytes": 6,
            "category": "caches",
            "command": "clean",
            "original_path": "/System/Library/system.txt",
            "rule_id": "sample",
            "run_id": "run-system",
            "timestamp": "2026-12-07T00:00:00+00:00",
            "trash_path": str(system),
        },
    )
    restored = perform_undo(project, "run-docs", policy=policy)
    assert restored.errors == []
    assert original.read_text(encoding="utf-8") == "notes"
    refused = perform_undo(project, "run-system", policy=policy)
    assert refused.restored == []
    assert refused.errors
    assert system.read_text(encoding="utf-8") == "system"


def test_missing_run_is_an_error(tmp_path):
    project = _project(tmp_path / "proj", tmp_path / "empty")
    result = perform_undo(project, "does-not-exist")
    assert result.restored == []
    assert result.errors
