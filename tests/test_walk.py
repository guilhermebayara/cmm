"""Parallel scandir walk skips symlinks and directories the caller rejects."""

from __future__ import annotations

from tidy.walk import walk_files


def test_walk_finds_nested_files_and_skips_symlinks(tmp_path):
    root = tmp_path / "tree"
    nested = root / "a" / "b"
    nested.mkdir(parents=True)
    (nested / "c.txt").write_text("c", encoding="utf-8")
    (root / "d.txt").write_text("d", encoding="utf-8")
    skipped = root / "skip"
    skipped.mkdir()
    (skipped / "nope.txt").write_text("no", encoding="utf-8")
    (root / "link.txt").symlink_to(root / "d.txt")
    outside = tmp_path / "outside.txt"
    outside.write_text("out", encoding="utf-8")
    (root / "out-link").symlink_to(outside)

    def skip(path):
        return path.name == "skip"

    parallel = walk_files(root, skip_dir=skip, workers=4)
    serial = walk_files(root, skip_dir=skip, workers=1)
    names = sorted(item.path.name for item in parallel.files)
    assert names == ["c.txt", "d.txt"]
    assert {item.path for item in parallel.files} == {item.path for item in serial.files}
    assert parallel.unreadable == 0
