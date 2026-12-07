"""macOS 13+ startup gate.

``require_macos_13`` is the only startup check. Tests that are not about the
gate never call it, and tests that are can patch ``macos_product_version``.
Called unpatched on a non-macOS host, it exits before any scan or Trash move.
"""

from __future__ import annotations

import platform
import subprocess
import sys


def macos_product_version() -> str | None:
    """Return the macOS product version, or None when this is not macOS.

    ``platform.mac_ver`` is the primary check. ``sw_vers -productVersion`` is
    consulted only if the kernel already reports Darwin and ``mac_ver`` is
    empty, which matches the usual macOS version check.
    """
    version = platform.mac_ver()[0].strip()
    if version:
        return version
    if platform.system() != "Darwin":
        return None
    try:
        completed = subprocess.run(
            ["sw_vers", "-productVersion"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    text = completed.stdout.strip()
    return text or None


def parse_version(version: str) -> tuple[int, int, int]:
    numbers: list[int] = []
    for piece in version.split("."):
        digits = []
        for character in piece:
            if not character.isdigit():
                break
            digits.append(character)
        if not digits:
            break
        numbers.append(int("".join(digits)))
    while len(numbers) < 3:
        numbers.append(0)
    return numbers[0], numbers[1], numbers[2]


def is_supported_macos() -> bool:
    version = macos_product_version()
    if version is None:
        return False
    major, _minor, _patch = parse_version(version)
    return major >= 13


def require_macos_13() -> None:
    """Exit when this host is not macOS 13 or later.

    This is intentionally a hard stop: the caller must not scan, hash, or
    move anything after ``SystemExit``.
    """
    if is_supported_macos():
        return
    version = macos_product_version()
    system = platform.system() or "unknown"
    reported = f"{system} {version}" if version else system
    sys.stderr.write(
        "tidy requires macOS 13 (Ventura) or later.\n"
        f"This system reports: {reported}.\n"
        "No files were scanned or changed.\n"
    )
    raise SystemExit(1)
