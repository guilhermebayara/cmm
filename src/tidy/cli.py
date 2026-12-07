"""Console script for tidy. The platform gate runs before any command."""

from __future__ import annotations

import sys
from pathlib import Path

import plistlib
import typer
from rich.console import Console
from rich.table import Table

from tidy.big import find_large
from tidy.clean import perform_clean, perform_undo
from tidy.collect import dedupe
from tidy.dupes import find_duplicates
from tidy.journal import summarize_runs
from tidy.platform_gate import require_macos_13
from tidy.project import ProjectPaths, discover_project
from tidy.quantities import format_size, parse_age, parse_size
from tidy.report import (
    big_payload,
    clean_payload,
    display_timestamp,
    dupes_payload,
    emit_json,
    runs_payload,
    scan_note,
    scan_payload,
    undo_payload,
)
from tidy.rules import load_rules
from tidy.safety import ProtectedPathError, load_policy
from tidy.startup import list_startup_items
from tidy.uninstall import perform_uninstall

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Move macOS caches and leftovers to the Trash. tidy does not delete files outright.",
)

console = Console()


def _json_option():
    """A fresh flag so each command owns its own Typer option."""
    return typer.Option(False, "--json", help="Print one JSON object instead of a table.")


def main(argv: list[str] | None = None) -> None:
    """Process entry point. Refuses non-macOS before Typer runs a command."""
    require_macos_13()
    if argv is None:
        app()
    else:
        app(args=argv, prog_name="tidy")


@app.command()
def scan(json_output: bool = _json_option()) -> None:
    """Show how much each rule would free. Does not delete or move anything."""
    project = _project(as_json=json_output)
    policy = load_policy(protect_file=project.protect_file)
    from tidy.collect import scan_rules

    scans = scan_rules(load_rules(project.rules_dir), policy)
    if json_output:
        emit_json(scan_payload(scans, project))
        return
    table = Table(title="tidy scan (nothing is deleted)")
    table.add_column("Category")
    table.add_column("Rule")
    table.add_column("Items", justify="right")
    table.add_column("Size", justify="right")
    table.add_column("FDA")
    table.add_column("Note")
    for item in scans:
        note = scan_note(item)
        table.add_row(
            item.rule.category,
            item.rule.id,
            str(len(item.candidates)),
            format_size(item.size),
            "yes" if item.rule.needs_full_disk_access else "no",
            note,
        )
    unique_candidates = dedupe(
        [candidate for item in scans for candidate in item.candidates]
    )
    unique = sum(candidate.size for candidate in unique_candidates)
    console.print(table)
    console.print(f"Unique size across rules: {format_size(unique)}")
    console.print("Scan does not move files. Use [bold]tidy clean[/bold] to preview a Trash run.")


@app.command()
def big(
    over: str = typer.Option("500MB", "--over", help="Minimum file size, for example 500MB."),
    older: str = typer.Option("180d", "--older", help="Minimum time since modification, for example 180d."),
    root: Path | None = typer.Option(
        None,
        "--root",
        help="Directory to scan. Defaults to your home folder.",
    ),
    limit: int = typer.Option(50, "--limit", min=1, help="Maximum rows to print."),
    json_output: bool = _json_option(),
) -> None:
    """List large files that have not been modified recently."""
    project = _project(as_json=json_output)
    policy = load_policy(protect_file=project.protect_file)
    try:
        min_bytes = parse_size(over)
        min_age = parse_age(older)
        start = policy.home if root is None else root
        found = find_large(start, policy, min_bytes=min_bytes, min_age_days=min_age)
    except (ProtectedPathError, ValueError, FileNotFoundError, NotADirectoryError) as exc:
        _fail(str(exc), as_json=json_output)
    if json_output:
        emit_json(big_payload(over=over, older=older, root=start, shown=found[:limit], total=len(found)))
        return
    table = Table(title=f"Files at least {over} and unmodified for {older}")
    table.add_column("Size", justify="right")
    table.add_column("Modified")
    table.add_column("Path")
    for item in found[:limit]:
        table.add_row(format_size(item.size), display_timestamp(item.mtime), str(item.path))
    console.print(table)
    if len(found) > limit:
        console.print(f"Showing {limit} of {len(found)} files.")
    if not found:
        console.print("No matching files.")
    console.print("This command only lists files.")


@app.command()
def dupes(
    folder: Path = typer.Argument(..., exists=True, file_okay=False, dir_okay=True, readable=True),
    json_output: bool = _json_option(),
) -> None:
    """Group identical files by size, then a partial hash, then full SHA-256."""
    project = _project(as_json=json_output)
    policy = load_policy(protect_file=project.protect_file)
    try:
        groups = find_duplicates(folder, policy)
    except (ProtectedPathError, FileNotFoundError, OSError) as exc:
        _fail(str(exc), as_json=json_output)
    if json_output:
        emit_json(dupes_payload(folder, groups))
        return
    if not groups:
        console.print(f"No duplicate files in {folder}.")
        return
    table = Table(title=f"Duplicates in {folder}")
    table.add_column("#", justify="right")
    table.add_column("Size", justify="right")
    table.add_column("SHA-256")
    table.add_column("Copies", justify="right")
    table.add_column("Paths")
    for index, group in enumerate(groups, start=1):
        preview = "\n".join(str(path) for path in group.paths[:8])
        extra = len(group.paths) - 8
        if extra > 0:
            preview = f"{preview}\nand {extra} more"
        table.add_row(str(index), format_size(group.size), group.digest[:16], str(len(group.paths)), preview)
    console.print(table)
    console.print("Duplicates are listed only. tidy dupes does not move files.")


@app.command()
def uninstall(
    app_path: Path = typer.Argument(..., exists=True, help="Path to an App.app bundle."),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="List leftovers and do not ask to move them.",
    ),
) -> None:
    """Find Library leftovers for an app and ask before each group goes to the Trash."""
    project = discover_project()
    policy = load_policy(protect_file=project.protect_file)
    interactive = not dry_run
    if interactive and not sys.stdin.isatty():
        interactive = False
        forced_dry = True
    else:
        forced_dry = False
    try:
        result = perform_uninstall(
            app_path,
            project,
            policy,
            dry_run=not interactive,
            confirm=lambda prompt: typer.confirm(prompt, default=False),
        )
    except (ProtectedPathError, FileNotFoundError, ValueError, plistlib.InvalidFileException) as exc:
        _fail(str(exc))
    _print_uninstall(result)
    if forced_dry:
        _fail(
            "No terminal available for confirmation. Nothing was moved. "
            "Re-run with --dry-run to preview."
        )
    if result.dry_run:
        console.print("Dry run. Nothing was moved. The .app bundle itself was left in place.")
        return
    if result.run_id and result.trashed:
        console.print(f"Run id: {result.run_id}")
        console.print(f"Logged to {project.log_file}")
        console.print(f"Restore with: tidy undo {result.run_id}")
    elif not result.trashed:
        console.print("Nothing was moved.")
    if result.errors:
        raise typer.Exit(code=1)


@app.command()
def clean(
    yes: bool = typer.Option(
        False,
        "--yes",
        help="Move matches to the Trash. Without this flag, clean is a dry run.",
    ),
    json_output: bool = _json_option(),
) -> None:
    """Move rule matches to the Trash. Dry run unless --yes."""
    project = _project(as_json=json_output)
    result = perform_clean(project, yes=yes)
    if json_output:
        emit_json(clean_payload(result, project))
        if result.errors:
            raise typer.Exit(code=1)
        return
    table = Table(title="tidy clean" + (" (dry run)" if result.dry_run else ""))
    table.add_column("Category")
    table.add_column("Rule")
    table.add_column("Items", justify="right")
    table.add_column("Size", justify="right")
    for item in result.scans:
        if item.skipped_reason or (not item.candidates and item.missing):
            continue
        table.add_row(
            item.rule.category,
            item.rule.id,
            str(len(item.candidates)),
            format_size(item.size),
        )
    console.print(table)
    movable_bytes = sum(candidate.size for candidate in result.movable)
    console.print(f"Would move {len(result.movable)} path(s), {format_size(movable_bytes)}.")
    if result.refused:
        console.print(f"Refused {len(result.refused)} protected path(s).")
    if result.dry_run:
        console.print("Dry run. Nothing was moved. Re-run with [bold]tidy clean --yes[/bold].")
        return
    console.print(f"Moved {len(result.trashed)} path(s) to the Trash.")
    for error in result.errors:
        console.print(f"[red]{error}[/red]")
    if result.run_id:
        console.print(f"Run id: {result.run_id}")
        console.print(f"Logged to {project.log_file}")
        console.print(f"Restore with: tidy undo {result.run_id}")
    if result.errors:
        raise typer.Exit(code=1)


@app.command()
def undo(
    run_id: str = typer.Argument(..., help="Run id printed by tidy clean --yes or tidy uninstall."),
    json_output: bool = _json_option(),
) -> None:
    """Move files from a logged run back out of the Trash."""
    project = _project(as_json=json_output)
    result = perform_undo(project, run_id)
    if json_output:
        emit_json(undo_payload(result, project))
        if result.errors or not result.restored:
            raise typer.Exit(code=1)
        return
    for record in result.restored:
        console.print(f"Restored {record['original_path']}")
    for error in result.errors:
        console.print(f"[red]{error}[/red]")
    if not result.restored and not result.errors:
        console.print(f"No Trash records for run {run_id}.")
    if result.errors or not result.restored:
        raise typer.Exit(code=1)
    console.print(f"Restored {len(result.restored)} path(s) for {run_id}.")


@app.command()
def runs(json_output: bool = _json_option()) -> None:
    """List Trash runs recorded in ./data/log.jsonl. Does not move files."""
    project = _project(as_json=json_output)
    try:
        summaries = summarize_runs(project.log_file)
    except (ValueError, OSError) as exc:
        _fail(str(exc), as_json=json_output)
    if json_output:
        emit_json(runs_payload(project, summaries))
        return
    if not summaries:
        console.print(f"No Trash runs in {project.log_file}.")
        return
    table = Table(title="Trash runs")
    table.add_column("Run id")
    table.add_column("When")
    table.add_column("Command")
    table.add_column("Items", justify="right")
    table.add_column("Size", justify="right")
    for item in summaries:
        when = display_timestamp(item["timestamp"]) if item["timestamp"] else ""
        table.add_row(
            item["run_id"],
            when,
            item["command"],
            str(item["items"]),
            format_size(int(item["bytes"])),
        )
    console.print(table)
    console.print(f"Logged in {project.log_file}. Restore one with [bold]tidy undo[/bold].")
    console.print("This command only lists runs.")


@app.command()
def startup() -> None:
    """List login items and LaunchAgents with codesign -dv status."""
    items = list_startup_items()
    table = Table(title="Login items and user LaunchAgents")
    table.add_column("Kind")
    table.add_column("Label")
    table.add_column("Path")
    table.add_column("Signing")
    for item in items:
        table.add_row(item.kind, item.label, item.path, item.signing)
    console.print(table)
    if not items:
        console.print("No user LaunchAgents or login items were found.")
    console.print("Signing status comes from codesign -dv on this Mac. No network calls are made.")


def _print_uninstall(result) -> None:
    plan = result.plan
    console.print(f"{plan.app}")
    console.print(f"Bundle id: {plan.bundle_id}")
    if not plan.groups:
        console.print("No leftovers found under ~/Library.")
        console.print("The .app bundle itself was not moved.")
        return
    table = Table(title="Leftovers")
    table.add_column("Group")
    table.add_column("Items", justify="right")
    table.add_column("Size", justify="right")
    table.add_column("Paths")
    for group in plan.groups:
        preview = "\n".join(str(path) for path in group.paths[:12])
        extra = len(group.paths) - 12
        if extra > 0:
            preview = f"{preview}\nand {extra} more"
        if group.unreadable:
            preview = f"{preview}\n({group.unreadable} unreadable; Full Disk Access may be required)"
        table.add_row(group.name, str(len(group.paths)), format_size(group.size), preview)
    console.print(table)


def _project(*, as_json: bool) -> ProjectPaths:
    try:
        return discover_project()
    except SystemExit as exc:
        if not as_json:
            raise
        text = exc.code if isinstance(exc.code, str) else (
            "Could not find ./rules and ./data/protect.txt.\n"
            "Run tidy from the tidy project directory."
        )
        _fail(text, as_json=True)


def _fail(message: str, *, as_json: bool = False) -> None:
    if as_json:
        emit_json({"ok": False, "error": message})
    else:
        console.print(f"[red]{message}[/red]")
    raise typer.Exit(code=1)

