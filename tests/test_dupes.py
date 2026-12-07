"""Duplicate grouping and the protected-folder refusal."""

from __future__ import annotations

from pathlib import Path

import pytest

from tidy.dupes import find_duplicates
from tidy.safety import ProtectedPathError, load_policy


def test_dupes_group_by_partial_then_full_hash(tmp_path):
    home = tmp_path / "home"
    folder = home / "work"
    folder.mkdir(parents=True)
    (folder / "a.bin").write_bytes(b"a" * 80)
    (folder / "b.bin").write_bytes(b"a" * 80)
    (folder / "c.bin").write_bytes(b"b" * 80)
    (folder / "link.bin").symlink_to(folder / "a.bin")
    policy = load_policy(home, None)

    groups = find_duplicates(folder, policy, workers=2)

    assert len(groups) == 1
    assert groups[0].size == 80
    assert len(groups[0].digest) == 64
    assert groups[0].paths == tuple(sorted((folder / "a.bin", folder / "b.bin")))
    assert all(path.exists() for path in groups[0].paths)


def test_dupes_do_not_read_documents(tmp_path):
    home = tmp_path / "home"
    (home / "work").mkdir(parents=True)
    (home / "Documents").mkdir()
    payload = b"same-bytes"
    (home / "work" / "one.bin").write_bytes(payload)
    (home / "Documents" / "two.bin").write_bytes(payload)
    policy = load_policy(home, None)

    assert find_duplicates(home, policy) == []
    with pytest.raises(ProtectedPathError):
        find_duplicates(home / "Documents", policy)
    with pytest.raises(ProtectedPathError):
        find_duplicates(Path("/Library"), policy)
    with pytest.raises(ProtectedPathError):
        find_duplicates(Path("/System"), policy)
