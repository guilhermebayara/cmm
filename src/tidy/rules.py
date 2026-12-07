"""Load ``./rules/*.yaml``. One file per category."""

from __future__ import annotations

import glob
import os
from dataclasses import dataclass
from pathlib import Path

import yaml

from tidy.safety import resolve_path


@dataclass(frozen=True)
class Rule:
    category: str
    id: str
    path: str
    min_age_days: float
    safety: str
    needs_full_disk_access: bool
    unit: str = "file"
    source: Path | None = None

    @property
    def anchor(self) -> Path:
        return rule_anchor(self.path)


def rule_anchor(pattern: str) -> Path:
    """Absolute directory a rule is rooted at, before any glob wildcard.

    ``..`` is resolved so a pattern cannot climb out of its prefix on paper.
    Wildcards stop the anchor: ``Backup/*`` is anchored at ``Backup``.
    """
    raw = os.path.expanduser(pattern.strip())
    if not raw:
        raise ValueError("rule path is empty")
    parts = Path(raw).parts
    if ".." in parts:
        raise ValueError(f"rule path must not contain '..': {pattern}")
    anchor: list[str] = []
    for part in parts:
        if any(character in part for character in "*?["):
            break
        if part == ".":
            continue
        anchor.append(part)
    if not anchor:
        return Path("/")
    return Path(*anchor)


def load_rules(rules_dir: Path) -> list[Rule]:
    files = sorted(rules_dir.glob("*.yaml"))
    if not files:
        raise FileNotFoundError(f"no rule files in {rules_dir}")
    rules: list[Rule] = []
    seen_categories: set[str] = set()
    seen_ids: set[str] = set()
    for file in files:
        data = yaml.safe_load(file.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"{file} must contain a mapping")
        category = data.get("category")
        if not isinstance(category, str) or not category:
            raise ValueError(f"{file} is missing category")
        if category in seen_categories:
            raise ValueError(f"category {category} is defined more than once")
        seen_categories.add(category)
        if file.stem != category:
            raise ValueError(f"{file.name} category is {category!r}; expected {file.stem!r}")
        items = data.get("rules")
        if not isinstance(items, list) or not items:
            raise ValueError(f"{file} has no rules")
        for item in items:
            if not isinstance(item, dict):
                raise ValueError(f"{file} has a rule that is not a mapping")
            rule = _rule_from_mapping(item, category, file)
            if rule.id in seen_ids:
                raise ValueError(f"duplicate rule id {rule.id}")
            seen_ids.add(rule.id)
            rules.append(rule)
    return rules


def _rule_from_mapping(item: dict, category: str, source: Path) -> Rule:
    required = ("id", "path", "min_age_days", "safety", "needs_full_disk_access")
    missing = [key for key in required if key not in item]
    if missing:
        raise ValueError(f"{source} rule is missing {', '.join(missing)}")
    unit = item.get("unit", "file")
    if unit not in {"file", "directory"}:
        raise ValueError(f"{source} rule {item.get('id')} has unit {unit!r}")
    path = str(item["path"])
    anchor = rule_anchor(path)
    if not anchor.is_absolute():
        raise ValueError(f"{source} rule path must expand to an absolute path: {path}")
    if unit == "directory" and not glob.has_magic(os.path.expanduser(path)):
        raise ValueError(
            f"{source} rule {item['id']} uses unit directory but the path is not a glob"
        )
    min_age = float(item["min_age_days"])
    if min_age < 0:
        raise ValueError(f"{source} rule {item['id']} has a negative age")
    return Rule(
        category=category,
        id=str(item["id"]),
        path=path,
        min_age_days=min_age,
        safety=str(item["safety"]).strip(),
        needs_full_disk_access=bool(item["needs_full_disk_access"]),
        unit=str(unit),
        source=source,
    )


def narrower_anchors(rule: Rule, rules: list[Rule]) -> list[Path]:
    """Anchors of other rules that live strictly inside this rule's anchor."""
    own = resolve_path(rule.anchor)
    found: list[Path] = []
    for other in rules:
        if other.id == rule.id:
            continue
        other_anchor = resolve_path(other.anchor)
        if other_anchor != own:
            try:
                other_anchor.relative_to(own)
            except ValueError:
                continue
            found.append(other_anchor)
    return found
