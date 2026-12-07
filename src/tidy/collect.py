"""Find files a rule would free. This module never deletes or trashes."""

from __future__ import annotations

import glob
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from tidy.rules import Rule, narrower_anchors
from tidy.safety import SafetyPolicy, contains, resolve_path
from tidy.walk import WalkResult, walk_files


@dataclass(frozen=True)
class Candidate:
    rule: Rule
    path: Path
    size: int
    mtime: float


@dataclass
class RuleScan:
    rule: Rule
    candidates: list[Candidate] = field(default_factory=list)
    unreadable: int = 0
    missing: bool = False
    skipped_reason: str | None = None

    @property
    def size(self) -> int:
        return sum(candidate.size for candidate in self.candidates)


def is_old(mtime: float, min_age_days: float, now: float) -> bool:
    return (now - mtime) / 86400 >= min_age_days


def scan_rules(
    rules: list[Rule],
    policy: SafetyPolicy,
    *,
    now: float | None = None,
    workers: int | None = None,
) -> list[RuleScan]:
    moment = time.time() if now is None else now
    return [scan_rule(rule, rules, policy, now=moment, workers=workers) for rule in rules]


def scan_rule(
    rule: Rule,
    rules: list[Rule],
    policy: SafetyPolicy,
    *,
    now: float,
    workers: int | None = None,
) -> RuleScan:
    anchor = resolve_path(rule.anchor)
    if policy.is_protected(anchor) or not contains(policy.home, anchor):
        return RuleScan(rule, skipped_reason="protected path")
    pattern = os.path.expanduser(rule.path)
    if not anchor.exists():
        return RuleScan(rule, missing=True)
    if glob.has_magic(pattern):
        matches = [Path(match) for match in glob.glob(pattern, recursive=True)]
    else:
        path = Path(pattern)
        if not path.exists():
            return RuleScan(rule, missing=True)
        matches = [path]

    blocked = narrower_anchors(rule, rules)
    scan = RuleScan(rule)

    def skip_dir(path: Path) -> bool:
        if policy.is_protected(path):
            return True
        resolved = resolve_path(path)
        return any(contains(anchor_path, resolved) for anchor_path in blocked)

    for match in matches:
        if match.is_symlink():
            continue
        try:
            resolved = resolve_path(match)
        except OSError:
            scan.unreadable += 1
            continue
        if policy.is_protected(resolved) or not contains(policy.home, resolved):
            continue
        if rule.unit == "directory":
            if not match.is_dir():
                continue
            if resolved == anchor or policy.is_too_broad(resolved):
                continue
            try:
                directory_mtime = match.stat().st_mtime
            except OSError:
                scan.unreadable += 1
                continue
            if not is_old(directory_mtime, rule.min_age_days, now):
                continue
            walked = walk_files(
                match,
                skip_dir=lambda path: policy.is_protected(path),
                workers=workers,
            )
            scan.unreadable += walked.unreadable
            size = sum(item.size for item in walked.files if not policy.is_protected(item.path))
            scan.candidates.append(Candidate(rule, resolved, size, directory_mtime))
            continue
        if match.is_file():
            _append_file(scan, rule, match, now)
            continue
        if match.is_dir():
            walked = walk_files(match, skip_dir=skip_dir, workers=workers)
            scan.unreadable += walked.unreadable
            _append_walk(scan, rule, walked, policy, now)
    return scan


def _append_file(scan: RuleScan, rule: Rule, path: Path, now: float) -> None:
    try:
        stat = path.stat()
    except OSError:
        scan.unreadable += 1
        return
    if is_old(stat.st_mtime, rule.min_age_days, now):
        scan.candidates.append(Candidate(rule, resolve_path(path), stat.st_size, stat.st_mtime))


def _append_walk(
    scan: RuleScan,
    rule: Rule,
    walked: WalkResult,
    policy: SafetyPolicy,
    now: float,
) -> None:
    for item in walked.files:
        if policy.is_protected(item.path):
            continue
        if is_old(item.mtime, rule.min_age_days, now):
            scan.candidates.append(Candidate(rule, resolve_path(item.path), item.size, item.mtime))


def dedupe(candidates: list[Candidate]) -> list[Candidate]:
    """Drop a path that is the same as, or inside, an earlier candidate."""
    ordered = sorted(candidates, key=lambda candidate: (len(candidate.path.parts), str(candidate.path)))
    kept: list[Candidate] = []
    for candidate in ordered:
        if any(contains(earlier.path, candidate.path) for earlier in kept):
            continue
        kept.append(candidate)
    return kept
