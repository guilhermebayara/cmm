"""Large-file listing skips protected directories and does not delete."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tidy.big import find_large
from tidy.safety import ProtectedPathError, load_policy


def _age(path: Path, days: float) -> None:
    stamp = path.stat().st_mtime - (days * 86400)
    os.utime(path, (stamp, stamp))


def test_find_large_filters_size_and_age_and_skips_protected(tmp_path):
    home = tmp_path / "home"
    visible = home / "work"
    visible.mkdir(parents=True)
    documents = home / "Documents"
    documents.mkdir()
    big_old = visible / "big-old.bin"
    big_old.write_bytes(b"x" * 80)
    _age(big_old, 30)
    big_new = visible / "big-new.bin"
    big_new.write_bytes(b"y" * 80)
    small_old = visible / "small-old.bin"
    small_old.write_bytes(b"z")
    _age(small_old, 30)
    secret = documents / "secret.bin"
    secret.write_bytes(b"s" * 80)
    _age(secret, 30)
    photos = home / "Library.photoslibrary"
    photos.mkdir()
    buried = photos / "buried.bin"
    buried.write_bytes(b"p" * 80)
    _age(buried, 30)

    policy = load_policy(home, None)
    found = find_large(home, policy, min_bytes=50, min_age_days=10)
    assert [item.path for item in found] == [big_old.resolve()]
    assert secret.read_bytes() == b"s" * 80

    with pytest.raises(ProtectedPathError):
        find_large(documents, policy, min_bytes=1, min_age_days=0)
