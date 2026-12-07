"""Login items and user LaunchAgents, with ``codesign -dv`` status.

All inspection is local. Nothing is opened over the network, and nothing
under /Library or /System is modified.
"""

from __future__ import annotations

import plistlib
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class StartupItem:
    kind: str
    label: str
    path: str
    signing: str


def list_startup_items(home: Path | None = None) -> list[StartupItem]:
    root = Path(home or Path.home())
    items = list_launch_agents(root)
    items.extend(list_login_items())
    return items


def list_launch_agents(home: Path, signer=None) -> list[StartupItem]:
    folder = Path(home) / "Library" / "LaunchAgents"
    if not folder.is_dir():
        return []
    sign = signer or codesign_status
    items: list[StartupItem] = []
    for plist in sorted(folder.glob("*.plist")):
        if plist.is_symlink() or not plist.is_file():
            continue
        label, program = _parse_agent(plist)
        signing = sign(program) if program is not None else "no-binary"
        items.append(
            StartupItem("launch-agent", label, str(program or plist), signing)
        )
    return items


def list_login_items(runner=None) -> list[StartupItem]:
    run = runner or _osascript
    names = _split_applescript_list(run(_LOGIN_NAMES))
    paths = _split_applescript_list(run(_LOGIN_PATHS))
    items: list[StartupItem] = []
    for index, name in enumerate(names):
        path = paths[index] if index < len(paths) else ""
        signing = codesign_status(Path(path)) if path else "missing"
        items.append(StartupItem("login-item", name, path, signing))
    return items


def codesign_status(path: Path | None) -> str:
    """Signing status from ``codesign -dv``. No network."""
    if path is None:
        return "missing"
    target = Path(path)
    if not target.exists():
        return "missing"
    try:
        completed = subprocess.run(
            ["codesign", "-dv", str(target)],
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except FileNotFoundError:
        return "unavailable"
    except subprocess.TimeoutExpired:
        return "unavailable"
    text = f"{completed.stderr or ''}\n{completed.stdout or ''}"
    lowered = text.lower()
    if "not signed" in lowered:
        return "unsigned"
    if "signature=adhoc" in lowered:
        return "ad-hoc"
    for line in text.splitlines():
        if line.startswith("Authority="):
            return "signed: " + line.split("=", 1)[1].strip()
    if completed.returncode == 0:
        return "signed"
    return "unsigned"


def _parse_agent(path: Path) -> tuple[str, Path | None]:
    try:
        with path.open("rb") as handle:
            data = plistlib.load(handle)
    except (OSError, plistlib.InvalidFileException):
        return path.stem, None
    if not isinstance(data, dict):
        return path.stem, None
    label = str(data.get("Label") or path.stem)
    program = data.get("Program")
    if isinstance(program, str) and program:
        return label, Path(program)
    arguments = data.get("ProgramArguments")
    if isinstance(arguments, list) and arguments and isinstance(arguments[0], str):
        return label, Path(arguments[0])
    return label, None


def _osascript(script: str) -> str:
    try:
        completed = subprocess.run(
            ["osascript", "-e", script],
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if completed.returncode != 0:
        return ""
    return completed.stdout.strip()


def _split_applescript_list(text: str) -> list[str]:
    if not text or text == "missing value":
        return []
    return [part.strip() for part in text.split(", ") if part.strip()]


_LOGIN_NAMES = 'tell application "System Events" to get the name of every login item'
_LOGIN_PATHS = 'tell application "System Events" to get the POSIX path of every login item'
