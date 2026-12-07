"""The package must not hard-delete user data or open the network."""

from __future__ import annotations

import re

from tests.conftest import ROOT

_BANNED = (
    re.compile(r"\bos\.remove\s*\("),
    re.compile(r"\bos\.unlink\s*\("),
    re.compile(r"\bshutil\.rmtree\s*\("),
    re.compile(r"\bshutil\.move\s*\("),
    re.compile(r"^\s*import\s+requests\b", re.MULTILINE),
    re.compile(r"^\s*import\s+httpx\b", re.MULTILINE),
    re.compile(r"^\s*import\s+urllib\b", re.MULTILINE),
    re.compile(r"^\s*from\s+urllib\b", re.MULTILINE),
    re.compile(r"^\s*from\s+requests\b", re.MULTILINE),
    re.compile(r"^\s*from\s+httpx\b", re.MULTILINE),
    re.compile(r"\burllib\.request\b"),
    re.compile(r"\bsocket\.create_connection\s*\("),
    re.compile(r"\bsocket\.connect\s*\("),
)


def test_sources_do_not_delete_or_dial_out():
    files = list((ROOT / "src" / "tidy").rglob("*.py"))
    assert files
    for path in files:
        text = path.read_text(encoding="utf-8")
        for pattern in _BANNED:
            assert pattern.search(text) is None, f"{path.name} matches {pattern.pattern}"
