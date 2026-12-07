"""Protected prefixes, including every shipped rule path."""

from __future__ import annotations

from pathlib import Path

import pytest

from tidy.rules import load_rules, rule_anchor
from tidy.safety import ProtectedPathError, load_policy
from tests.conftest import ROOT

CATEGORIES = {
    "caches",
    "logs",
    "xcode",
    "package-managers",
    "browsers",
    "ios-backups",
}


def test_every_rule_path_is_outside_protected_prefixes():
    rules_dir = ROOT / "rules"
    protect = ROOT / "data" / "protect.txt"
    rules = load_rules(rules_dir)
    policy = load_policy(Path.home(), protect)
    files = sorted(path.name for path in rules_dir.glob("*.yaml"))
    assert files == [
        "browsers.yaml",
        "caches.yaml",
        "ios-backups.yaml",
        "logs.yaml",
        "package-managers.yaml",
        "xcode.yaml",
    ]
    assert {rule.category for rule in rules} == CATEGORIES
    assert rules, "expected at least one rule"
    for rule in rules:
        assert ".." not in rule.path
        expanded = rule_anchor(rule.path)
        assert expanded.is_absolute()
        assert expanded != policy.home
        try:
            expanded.relative_to(policy.home)
        except ValueError:
            pytest.fail(f"{rule.id} anchor {expanded} is outside the user home")
        prefix = policy.matching_prefix(expanded)
        assert prefix is None, f"{rule.id} path {expanded} is inside {prefix}"
        for candidate in (expanded, expanded / "example-file"):
            assert not policy.is_protected(candidate), candidate


def test_system_library_differs_from_user_library():
    policy = load_policy(Path.home(), ROOT / "data" / "protect.txt")
    home = policy.home
    assert policy.is_protected(Path("/System"))
    assert policy.is_protected(Path("/System/Library/CoreServices"))
    assert policy.is_protected(Path("/Library"))
    assert policy.is_protected(Path("/Library/Preferences/somefile"))
    assert policy.is_protected(home / "Documents")
    assert policy.is_protected(home / "Documents" / "notes.txt")
    assert policy.is_protected(home / "Desktop")
    assert policy.is_protected(home / "Desktop" / "photo.png")
    assert not policy.is_protected(home / "Library")
    assert not policy.is_protected(home / "Library" / "Caches")
    assert not policy.is_protected(home / "Library" / "Logs" / "app.log")
    assert not policy.is_protected(home / "Library" / "Caches" / "example")


def test_runtime_refuses_protected_candidates():
    policy = load_policy(Path.home(), ROOT / "data" / "protect.txt")
    home = policy.home
    other_name = "not-" + home.name
    refused = [
        Path("/System/Library"),
        Path("/Library/Logs"),
        home / "Documents" / "taxes.pdf",
        home / "Desktop" / "notes.txt",
        home / ".ssh" / "id_ed25519",
        home / "Pictures" / "img.jpg",
        home / "Library" / "Mail" / "box",
        home / "Library" / "Photos" / "library",
        Path("/Users") / other_name / "Library" / "Caches",
        Path("/home") / other_name / "Documents",
    ]
    if home.parts[1] == "home":
        refused.append(Path("/Users") / home.name / "Library")
    else:
        refused.append(Path("/home") / home.name / "Library")
    for path in refused:
        assert policy.is_protected(path), path
        with pytest.raises(ProtectedPathError):
            policy.ensure_deletable(path)
    allowed = home / "Library" / "Caches" / "com.example.App" / "cache.db"
    assert policy.ensure_deletable(allowed) == allowed.resolve()
    with pytest.raises(ProtectedPathError):
        policy.ensure_deletable(home / "Library" / "Caches")


def test_protect_txt_entries_are_refused(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    secret = home / "keep"
    secret.mkdir()
    protect = tmp_path / "protect.txt"
    protect.write_text(f"{secret}\n# comment\n\n", encoding="utf-8")
    policy = load_policy(home, protect)
    assert policy.is_protected(secret / "a.txt")
    with pytest.raises(ProtectedPathError):
        policy.ensure_deletable(secret / "a.txt")
    assert not policy.is_protected(home / "Library" / "Caches" / "ok")


def test_documents_anchor_is_protected():
    home = Path.home()
    policy = load_policy(home, None)
    anchor = rule_anchor(str(home / "Documents" / "notes" / "*"))
    assert policy.is_protected(anchor)
    with pytest.raises(ValueError):
        rule_anchor(str(home / "Library" / "Caches" / ".." / ".." / "Documents"))
