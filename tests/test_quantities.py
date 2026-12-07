"""Size and age parsing."""

from __future__ import annotations

import pytest

from tidy.quantities import parse_age, parse_size


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("500MB", 500 * 1024**2),
        ("500 MB", 500 * 1024**2),
        ("500mb", 500 * 1024**2),
        ("1.5KB", int(1.5 * 1024)),
        ("2GB", 2 * 1024**3),
        ("10B", 10),
        ("1TB", 1024**4),
        ("2MiB", 2 * 1024**2),
    ],
)
def test_parse_size(text, expected):
    assert parse_size(text) == expected


@pytest.mark.parametrize("text", ["", "500", "500XB", "about 500MB", "-1MB"])
def test_parse_size_rejects_junk(text):
    with pytest.raises(ValueError):
        parse_size(text)


@pytest.mark.parametrize(
    ("text", "days"),
    [
        ("180d", 180),
        ("180D", 180),
        ("180 d", 180),
        ("2w", 14),
        ("1y", 365),
        ("6m", 180),
        ("1 month", 30),
        ("2 weeks", 14),
    ],
)
def test_parse_age(text, days):
    assert parse_age(text) == days


@pytest.mark.parametrize("text", ["", "180", "180 hours", "180x", "-3d"])
def test_parse_age_rejects_junk(text):
    with pytest.raises(ValueError):
        parse_age(text)
