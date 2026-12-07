# tidy

`tidy` is a macOS 13+ cleanup CLI. It measures caches and leftovers, and when you say so it moves them to the Trash. It does not delete files outright, it does not phone home, and it does not scan for malware. A SwiftUI app in [`macos/`](macos/) is a window on the same commands. The app does not delete files itself.

On anything other than macOS 13 (Ventura) or later, `tidy` prints an error and exits before it reads rules or touches a file.

## Install

From this directory:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e .
```

`pip install -e .` installs the `tidy` console script. Rules live in `./rules/*.yaml` and the deny list lives in `./data/protect.txt`. An editable install also finds those files from the checkout when you run `tidy` from another directory.

## Commands

| Command | What it does |
| --- | --- |
| `tidy scan` | For each rule, how much would be freed. Parallel directory walk. Never deletes. |
| `tidy big --over 500MB --older 180d` | Files at least that size whose modification time is at least that old. Lists only. |
| `tidy dupes <folder>` | Groups identical files by size, then a 64 KiB hash, then full SHA-256. Lists only. |
| `tidy uninstall <App.app>` | Reads the bundle id and lists leftovers under `~/Library` (`Application Support`, `Caches`, `Preferences`, `Containers`, `LaunchAgents`). Asks before each group goes to the Trash. `--dry-run` lists only. The `.app` bundle itself is left in place. |
| `tidy clean` | Dry run. Prints what would move. |
| `tidy clean --yes` | Moves matches to the Trash and appends a line per move to `./data/log.jsonl`. |
| `tidy undo <run-id>` | Moves that run's items back out of the Trash when they are still there. |
| `tidy runs` | Lists Trash runs recorded in `./data/log.jsonl`. Does not move files. |
| `tidy startup` | Lists login items and `~/Library/LaunchAgents`, with signing status from `codesign -dv`. Local only. |

Sizes accept forms like `500MB`, `1.5GB`, and `100KB` (1024-based). Ages accept `180d`, `4w`, `6m` (30-day months), and `1y`.

`tidy clean` without `--yes` is always a dry run, including in a terminal and including `tidy clean --json`. Nothing is moved unless you pass `--yes`. Uninstall is the opposite: it asks about each group unless you pass `--dry-run`.

`tidy scan`, `tidy clean`, `tidy undo`, `tidy runs`, `tidy big`, and `tidy dupes` accept `--json`. They print one JSON object. Tables stay the default. The app uses `--json`.

## Tidy app

`macos/` is a SwiftUI app for macOS 13 or later, named Tidy. It calls the `tidy` command on `PATH` (`tidy scan`, `tidy clean`, `tidy clean --yes`, `tidy runs`, `tidy undo`, and, on the Find screen, `tidy big` and `tidy dupes`). Clean shows the dry-run plan first. The Trash button asks you to confirm, and only that confirmation runs `tidy clean --yes`. Undo lists run ids from `./data/log.jsonl` via `tidy runs`, then runs `tidy undo` for the one you pick.

The app will not scan, clean, or undo unless the first `tidy` on `PATH` is this cleanup CLI. Its `--help` text contains “does not delete files outright”. macOS also ships HTML Tidy at `/usr/bin/tidy`. That binary is a different program. Activate this project's virtualenv so the cleanup command comes first, then launch Tidy from that Terminal.

### Build and open

From the repository root:

```bash
source .venv/bin/activate
cd macos
swift build -c release
.build/release/Tidy
```

`swift run -c release` builds and opens the same window. Full Disk Access applies to the Terminal or iTerm you launched it from, the same way it does for the CLI.

To build a `Tidy.app` bundle, so Full Disk Access applies to Tidy:

```bash
source .venv/bin/activate
./macos/scripts/build-app.sh
open macos/dist/Tidy.app
```

A bundle opened from Finder does not inherit your shell `PATH`. If the cleanup `tidy` lives only in `.venv/bin`, the window explains that and leaves scan, clean, and undo off. Launch `.build/release/Tidy` from the activated Terminal, or install the `tidy` console script on a directory the GUI process already searches, ahead of `/usr/bin`.

`swift test` inside `macos/` checks the command lines the app is allowed to run. A preview is `tidy clean --json`. A confirmed clean is `tidy clean --yes --json`.

## Full Disk Access

Some of your own files are unreadable until the process running `tidy` has Full Disk Access. Safari's caches and iPhone backups are the rules that need it. When you use the CLI, or you launch the Tidy binary from a shell, that process is Terminal or iTerm. When you open `Tidy.app`, that process is Tidy. Grant it like this:

1. Open **System Settings**.
2. Go to **Privacy & Security → Full Disk Access**.
3. Turn **Terminal** on if you run `tidy` or the Tidy binary from Terminal. If it is not listed, click **+** and choose `/Applications/Utilities/Terminal.app` (or iTerm, if that is what you use). Turn **Tidy** on if you open `Tidy.app`.
4. Quit that app and open it again. macOS only applies the permission to new processes.

`tidy` does not prompt for this and does not try to get around it. If a rule needs Full Disk Access and some paths cannot be read, `tidy scan` says so and still reports the size it could measure. The scan screen shows that same note.

## Trash undo

`send2trash` moves a file to the Trash and forgets where it came from. `tidy` records both paths itself.

Every Trash move appends one JSON object to `./data/log.jsonl`:

- `run_id` — printed at the end of `tidy clean --yes` and after an uninstall that moved something
- `original_path` — where the file lived
- `trash_path` — where it landed in the Trash
- `timestamp`, `action` (`trash`), and the rule or bundle id

`tidy undo <run-id>` reads those lines and renames each `trash_path` back to `original_path`. If you have already emptied the Trash, or the original path is occupied, that item is left alone and undo tells you. A second undo of the same run finds nothing left to restore.

Example:

```bash
tidy clean --yes
# Run id: 0123abc...
tidy undo 0123abc
```

## Why some paths are never cleaned

These prefixes are refused while planning a clean and again immediately before any Trash move:

- **`/System`** — the operating system. A cleanup tool has no business there.
- **`/Library`** — the system Library, shared by every account. `~/Library` (your user Library) is the one the rules use. The two are different paths; a rule that says `~/Library/Caches` does not match `/Library`.
- **Other users' home folders** — `/Users/<someone-else>` and `/home/<someone-else>`, whether or not that folder exists. `tidy` only cleans the account that launched it.
- **`~/Documents` and `~/Desktop`** — personal files, not caches. They are not rebuildable the way `~/Library/Caches` is.
- **`./data/protect.txt`** — extra paths you add, one per line (`~` is expanded). The copy in this repo also lists Pictures, Movies, Music, `~/.ssh`, Mail, Messages, Photos, and iCloud Drive (`~/Library/Mobile Documents`).

`tests/test_safety.py` expands every path in `./rules/*.yaml` and fails if any anchor sits inside one of those prefixes. A rule that points at Documents, another account, or `/Library` does not get to run.

Trash moves also have to land strictly inside your home, and a single move cannot be your home folder or a whole top-level Library directory such as `~/Library/Caches`. File rules move old files inside those directories. Directory rules are globs (`DerivedData/*`, `Backup/*`) so one project or one device backup is one Trash item.

## Rules

One YAML file per category in `./rules`:

- `caches.yaml` — `~/Library/Caches`
- `logs.yaml` — `~/Library/Logs`
- `xcode.yaml` — `~/Library/Developer/Xcode/DerivedData/*`
- `package-managers.yaml` — Homebrew, pip, npm, and cargo caches
- `browsers.yaml` — Chrome, Safari, and Firefox caches
- `ios-backups.yaml` — `~/Library/Application Support/MobileSync/Backup/*`

Each rule has a path glob, a minimum age in days, a safety note, and a boolean for Full Disk Access. Files newer than the age stay put. Symlinks are not followed and are not moved.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

The platform check is a normal function. Tests other than that check do not call it, so `pytest` runs on Linux. The check itself, when nothing is patched, still refuses a non-macOS system.

## What this tool does not do

No account, no telemetry, and no network calls. There is no malware scan, no menu-bar monitor, no maintenance script, and no Photos library cleanup. The Tidy app stays inside those same limits: it has no menu-bar agent, it does not scan for malware, and it does not clean a Photos library.
