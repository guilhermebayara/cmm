"""Bundle leftovers are limited to the app's own Library paths."""

from __future__ import annotations

import os
import plistlib
from pathlib import Path

from tidy.project import ProjectPaths
from tidy.safety import load_policy
from tidy.startup import codesign_status, list_launch_agents, list_login_items
from tidy.uninstall import find_leftovers, perform_uninstall


def _plist(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        plistlib.dump(payload, handle)


def test_leftovers_match_bundle_id_only(tmp_path):
    home = tmp_path / "home"
    app = tmp_path / "Demo.app"
    _plist(
        app / "Contents" / "Info.plist",
        {"CFBundleIdentifier": "com.example.Tidy", "CFBundleName": "Tidy"},
    )
    library = home / "Library"
    (library / "Caches" / "com.example.Tidy").mkdir(parents=True)
    (library / "Caches" / "com.example.Tidy" / "cache.bin").write_bytes(b"x" * 20)
    (library / "Caches" / "com.example.Other").mkdir(parents=True)
    (library / "Caches" / "com.example.Other" / "nope.bin").write_bytes(b"nope")
    (library / "Application Support" / "com.example.Tidy").mkdir(parents=True)
    (library / "Application Support" / "com.example.Tidy" / "state.txt").write_text(
        "state", encoding="utf-8"
    )
    (library / "Containers" / "com.example.Tidy" / "Data").mkdir(parents=True)
    (library / "Preferences").mkdir(parents=True)
    (library / "Preferences" / "com.example.Tidy.plist").write_bytes(b"pref")
    (library / "Preferences" / "com.example.TidyExtra.plist").write_bytes(b"no")
    by_host = library / "Preferences" / "ByHost"
    by_host.mkdir()
    (by_host / "com.example.Tidy.ABCD.plist").write_bytes(b"host")
    (by_host / "com.example.Tidy.other.App.plist").write_bytes(b"no")
    _plist(
        library / "LaunchAgents" / "com.example.Tidy.plist",
        {"Label": "com.example.Tidy", "ProgramArguments": [str(app)]},
    )
    _plist(
        library / "LaunchAgents" / "com.other.Thing.plist",
        {"Label": "com.other.Thing", "ProgramArguments": ["/usr/bin/true"]},
    )
    policy = load_policy(home, None)
    plan = find_leftovers(app, policy)
    found = {group.name: [path.name for path in group.paths] for group in plan.groups}
    assert plan.bundle_id == "com.example.Tidy"
    assert "com.example.Other" not in str(found)
    assert "com.example.TidyExtra.plist" not in str(found)
    assert "com.other.Thing.plist" not in str(found)
    assert found["Caches"] == ["com.example.Tidy"]
    assert found["Application Support"] == ["com.example.Tidy"]
    assert found["Containers"] == ["com.example.Tidy"]
    assert set(found["Preferences"]) == {
        "com.example.Tidy.plist",
        "com.example.Tidy.ABCD.plist",
    }
    assert found["LaunchAgents"] == ["com.example.Tidy.plist"]


def test_dry_run_uninstall_does_not_confirm_or_trash(tmp_path, monkeypatch):
    home = tmp_path / "home"
    app = tmp_path / "Demo.app"
    _plist(app / "Contents" / "Info.plist", {"CFBundleIdentifier": "com.example.Tidy"})
    cache = home / "Library" / "Caches" / "com.example.Tidy"
    cache.mkdir(parents=True)
    (cache / "cache.bin").write_bytes(b"cache")
    project_root = tmp_path / "proj"
    (project_root / "rules").mkdir(parents=True)
    (project_root / "data").mkdir()
    (project_root / "data" / "protect.txt").write_text("# none\n", encoding="utf-8")
    project = ProjectPaths(project_root)
    policy = load_policy(home, project.protect_file)

    def boom(path):
        raise AssertionError(path)

    monkeypatch.setattr("tidy.trash._send2trash", boom)

    def confirm(_prompt: str) -> bool:
        raise AssertionError("dry run asked for confirmation")

    result = perform_uninstall(app, project, policy, dry_run=True, confirm=confirm)
    assert result.trashed == []
    assert (cache / "cache.bin").read_bytes() == b"cache"


def test_uninstall_asks_per_group(tmp_path, monkeypatch):
    home = tmp_path / "home"
    app = tmp_path / "Demo.app"
    _plist(app / "Contents" / "Info.plist", {"CFBundleIdentifier": "com.example.Tidy"})
    library = home / "Library"
    cache = library / "Caches" / "com.example.Tidy"
    cache.mkdir(parents=True)
    (cache / "cache.bin").write_bytes(b"cache")
    support = library / "Application Support" / "com.example.Tidy"
    support.mkdir(parents=True)
    (support / "state.txt").write_text("keep", encoding="utf-8")
    project_root = tmp_path / "proj"
    (project_root / "rules").mkdir(parents=True)
    (project_root / "data").mkdir()
    (project_root / "data" / "protect.txt").write_text("# none\n", encoding="utf-8")
    project = ProjectPaths(project_root)
    policy = load_policy(home, project.protect_file)
    trash = tmp_path / "Trash" / "files"
    trash.mkdir(parents=True)

    def fake_send2trash(path: str) -> None:
        os.rename(path, trash / Path(path).name)

    monkeypatch.setattr("tidy.trash.trash_roots", lambda: [trash])
    monkeypatch.setattr("send2trash.send2trash", fake_send2trash)
    prompts: list[str] = []

    def confirm(prompt: str) -> bool:
        prompts.append(prompt)
        return prompt.startswith("Move Caches")

    result = perform_uninstall(app, project, policy, dry_run=False, confirm=confirm)
    assert len(prompts) == 2
    assert result.run_id
    assert len(result.trashed) == 1
    record = result.trashed[0]
    assert {"run_id", "original_path", "trash_path", "action"} <= set(record)
    assert record["original_path"] == str(cache.resolve())
    assert not cache.exists()
    assert (support / "state.txt").read_text(encoding="utf-8") == "keep"
    logged = project.log_file.read_text(encoding="utf-8")
    assert record["run_id"] in logged
    assert record["trash_path"] in logged


def test_startup_lists_launch_agents_without_network(tmp_path):
    home = tmp_path / "home"
    binary = tmp_path / "helper"
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    _plist(
        home / "Library" / "LaunchAgents" / "com.example.agent.plist",
        {"Label": "com.example.agent", "ProgramArguments": [str(binary)]},
    )
    signed: list[Path] = []

    def signer(path: Path) -> str:
        signed.append(path)
        return "signed: test"

    items = list_launch_agents(home, signer=signer)
    assert len(items) == 1
    assert items[0].kind == "launch-agent"
    assert items[0].label == "com.example.agent"
    assert items[0].signing == "signed: test"
    assert signed == [binary]
    assert codesign_status(tmp_path / "missing-binary") == "missing"

    def runner(script: str) -> str:
        if "POSIX path" in script:
            return "/Applications/Alpha.app, /Applications/Beta.app"
        return "Alpha, Beta"

    login = list_login_items(runner=runner)
    assert [item.label for item in login] == ["Alpha", "Beta"]
    assert [item.kind for item in login] == ["login-item", "login-item"]
    assert login[0].signing == "missing"
