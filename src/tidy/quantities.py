"""Parse sizes (``500MB``) and ages (``180d``)."""

from __future__ import annotations

import re

_SIZE_UNITS = {
    "B": 1,
    "K": 1024,
    "KB": 1024,
    "KIB": 1024,
    "M": 1024**2,
    "MB": 1024**2,
    "MIB": 1024**2,
    "G": 1024**3,
    "GB": 1024**3,
    "GIB": 1024**3,
    "T": 1024**4,
    "TB": 1024**4,
    "TIB": 1024**4,
}

# Months are 30 days. This is a cleanup threshold, not a calendar.
_AGE_UNITS = {
    "D": 1,
    "DAY": 1,
    "DAYS": 1,
    "W": 7,
    "WEEK": 7,
    "WEEKS": 7,
    "M": 30,
    "MO": 30,
    "MONTH": 30,
    "MONTHS": 30,
    "Y": 365,
    "YEAR": 365,
    "YEARS": 365,
}

_QUANTITY = re.compile(r"\s*(\d+(?:\.\d+)?)\s*([A-Za-z]+)\s*")


def parse_size(text: str) -> int:
    """Parse a binary size. ``500MB`` is ``500 * 1024 * 1024`` bytes."""
    number, unit = _split(text, "size")
    factor = _SIZE_UNITS.get(unit.upper())
    if factor is None:
        raise ValueError(f"cannot parse size {text!r}; use a value like 500MB")
    return int(number * factor)


def parse_age(text: str) -> float:
    """Parse an age into days. ``180d`` is 180, ``2w`` is 14, ``6m`` is 180."""
    number, unit = _split(text, "age")
    factor = _AGE_UNITS.get(unit.upper())
    if factor is None:
        raise ValueError(f"cannot parse age {text!r}; use a value like 180d")
    return float(number) * factor


def format_size(num_bytes: int) -> str:
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if unit == "B":
            if value < 1024:
                return f"{int(value)} B"
        elif value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{num_bytes} B"


def _split(text: str, kind: str) -> tuple[float, str]:
    match = _QUANTITY.fullmatch(text or "")
    if match is None:
        example = "500MB" if kind == "size" else "180d"
        raise ValueError(f"cannot parse {kind} {text!r}; use a value like {example}")
    return float(match.group(1)), match.group(2)
