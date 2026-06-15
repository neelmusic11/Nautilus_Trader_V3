"""ntv3 strategy logs — read-only tail of a strategy's host log.

BP-001 (Phase B+) third verb. Tails the per-strategy host log directory
`logs/<alias>/` that `ntv3 strategy deploy` creates and the container
bind-mounts. Defaults to the last 50 lines; `--follow` streams appended lines
until interrupted.

READ-ONLY CONTRACT (BP-001): opens the log file for reading only. It never
runs a docker/compose command, never mutates a config, never touches the venue
or PG — it reads bytes already written to disk. (Note: this reads the host log
file directly rather than shelling out to `docker logs`, so it needs no Docker
and works during the blackout.)

PATH SAFETY: `alias` comes straight from argv, so it is validated as a single
in-tree path component and the resolved log directory + chosen file are checked
to stay inside `logs/` — the same containment `deploy.py` applies to its
user-supplied paths. Without this, `logs '../../../etc'` would be an
arbitrary-file-read primitive (audit L-1/L-2).

Exit codes:
  0 — lines printed (or clean Ctrl-C out of --follow)
  1 — user error (bad alias / no log directory / no log file / negative -n)
  2 — system error (logs/ root missing)
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import List, Optional

from ntv3.strategy import _overlays

_DEFAULT_LINES = 50
_FOLLOW_POLL_S = 0.5


def register_subparser(strategy_subparsers: argparse._SubParsersAction) -> None:
    p = strategy_subparsers.add_parser(
        "logs",
        help="tail a deployed strategy's host log (read-only)",
        description=(
            "Read-only tail of logs/<alias>/. Prints the last N lines (default "
            f"{_DEFAULT_LINES}); --follow streams new lines until interrupted."
        ),
    )
    p.add_argument(
        "alias",
        help="the strategy overlay alias (strategies.d/<alias>.yml stem) whose "
        "logs/<alias>/ directory to tail.",
    )
    p.add_argument(
        "-n", "--lines", type=int, default=_DEFAULT_LINES,
        help=f"number of trailing lines to print (default {_DEFAULT_LINES}).",
    )
    p.add_argument(
        "-f", "--follow", action="store_true",
        help="keep the file open and print new lines as they are written "
        "(Ctrl-C to stop).",
    )
    p.add_argument(
        "--root",
        default=None,
        help="NT-V3 repo root (defaults to the installed package's repo).",
    )
    p.set_defaults(func=run)


def _within(path: Path, boundary_resolved: Path) -> bool:
    """True if `path` resolves to `boundary_resolved` or somewhere inside it.

    Used to reject a symlink (in the log dir, or swapped in mid-follow) that
    points outside the strategy's own log directory — without this a symlink
    would leak arbitrary host files (audit L-2 / R2-01).
    """
    try:
        r = path.resolve()
    except OSError:
        return False
    return r == boundary_resolved or boundary_resolved in r.parents


def _pick_log_file(log_dir: Path) -> Optional[Path]:
    """Choose which file in logs/<alias>/ to tail, staying inside log_dir.

    Prefers `strategy.log`; otherwise the most-recently-modified `*.log`;
    otherwise the most-recently-modified file. Any candidate whose resolved
    path escapes `log_dir` (a symlink pointing outside) is rejected.
    """
    log_dir_r = log_dir.resolve()

    canonical = log_dir / "strategy.log"
    if canonical.is_file() and _within(canonical, log_dir_r):
        return canonical

    def _newest(paths) -> Optional[Path]:
        kept = [p for p in paths if p.is_file() and _within(p, log_dir_r)]
        kept.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return kept[0] if kept else None

    return _newest(log_dir.glob("*.log")) or _newest(log_dir.iterdir())


def _tail_lines(path: Path, n: int) -> List[str]:
    """Return the last n lines of a (possibly large) file, read-only.

    Reads from the end in blocks so a multi-GB rotating log is not loaded
    whole. Splits on `\\n` only (never `str.splitlines()`, which over-splits on
    form-feed / NEL / line-separator and corrupts the count — audit A3).
    """
    if n <= 0:
        return []
    block = 8192
    data = b""
    newlines = 0
    with path.open("rb") as fh:
        fh.seek(0, 2)
        pos = fh.tell()
        while pos > 0 and newlines <= n:
            read = min(block, pos)
            pos -= read
            fh.seek(pos)
            chunk = fh.read(read)
            data = chunk + data
            newlines += chunk.count(b"\n")
    text = data.decode("utf-8", errors="replace")
    # Split on newline only; drop one trailing empty element from a final "\n"
    # and strip carriage returns so CRLF logs render cleanly.
    lines = [ln.rstrip("\r") for ln in text.split("\n")]
    if lines and lines[-1] == "":
        lines.pop()
    return lines[-n:]


def _resolve_log_dir(root: Path, alias: str) -> tuple:
    """Resolve + validate logs/<alias>/. Returns (path, exit_code, message).

    On success exit_code is None. On failure path is None and the caller emits
    `message` to stderr with the given exit code.
    """
    logs_root = root / "logs"
    if not logs_root.is_dir():
        return None, 2, (
            f"No logs/ directory under {root}. Pass --root to point at the "
            f"NT-V3 repo."
        )
    log_dir = _overlays.safe_child(logs_root, alias)
    if log_dir is None:
        return None, 1, (
            f"'{alias}' is not a valid strategy alias. The alias is a single "
            f"name like 'at-v11-ho' (no slashes or '..'); run "
            f"`ntv3 strategy list` to see the deployed aliases."
        )
    if not log_dir.is_dir():
        return None, 1, (
            f"No log directory logs/{alias}/. Run `ntv3 strategy list` to see "
            f"deployed aliases, or check the alias spelling."
        )
    return log_dir, None, ""


def run(args: argparse.Namespace) -> int:
    return _overlays.guarded("read strategy logs", _run, args)


def _run(args: argparse.Namespace) -> int:
    if args.lines < 0:
        print(
            f"--lines must be zero or positive (got {args.lines}).",
            file=sys.stderr,
        )
        return 1

    root = _overlays.resolve_root(getattr(args, "root", None))
    log_dir, code, msg = _resolve_log_dir(root, args.alias)
    if log_dir is None:
        print(msg, file=sys.stderr)
        return code

    log_file = _pick_log_file(log_dir)
    if log_file is None:
        print(
            f"logs/{args.alias}/ exists but contains no log file yet — the "
            f"strategy may not have started, or has not written output.",
            file=sys.stderr,
        )
        return 1

    try:
        for line in _tail_lines(log_file, args.lines):
            print(line)
    except OSError as e:
        print(f"Could not read {log_file}: {type(e).__name__}: {e}", file=sys.stderr)
        return 1

    if not getattr(args, "follow", False):
        return 0
    return _follow(log_file, log_dir)


def _follow(log_file: Path, log_dir: Path) -> int:
    """Stream appended bytes until interrupted, reopening on rotation.

    Tracks the file's inode + size each idle poll: a changed inode means a
    rename-rotate (logrotate default), a shrunk size means a copytruncate — in
    both cases reopen so the tail doesn't silently freeze (audit A2). Each
    reopen re-validates that the path still resolves inside log_dir, so a
    symlink swapped in mid-follow cannot leak an out-of-tree file (audit R2-01).
    """
    log_dir_r = log_dir.resolve()
    if not _within(log_file, log_dir_r):
        print(f"\nRefusing to follow {log_file}: it points outside "
              f"{log_dir}.", file=sys.stderr)
        return 1
    print(f"\n--- following {log_file} (Ctrl-C to stop) ---", file=sys.stderr)
    try:
        fh = log_file.open("r", encoding="utf-8", errors="replace")
        fh.seek(0, 2)
        cur_ino = log_file.stat().st_ino
        try:
            while True:
                chunk = fh.read()
                if chunk:
                    sys.stdout.write(chunk)
                    sys.stdout.flush()
                    continue
                time.sleep(_FOLLOW_POLL_S)
                # Detect rotation: inode changed (rename) or file shrank
                # below our read position (truncate).
                try:
                    st = log_file.stat()
                except FileNotFoundError:
                    continue  # mid-rotation; wait for the new file to appear
                if st.st_ino != cur_ino or st.st_size < fh.tell():
                    # Re-validate before reopening: the rotated-in file must
                    # still be inside the log dir (no symlink escape).
                    if not _within(log_file, log_dir_r):
                        print(f"\nStopped following {log_file}: it now points "
                              f"outside {log_dir}.", file=sys.stderr)
                        return 1
                    fh.close()
                    fh = log_file.open("r", encoding="utf-8", errors="replace")
                    cur_ino = log_file.stat().st_ino
        finally:
            fh.close()
    except KeyboardInterrupt:
        print("", file=sys.stderr)  # clean newline after ^C
        return 0
    except OSError as e:
        print(f"\nStopped following {log_file}: {type(e).__name__}: {e}",
              file=sys.stderr)
        return 1
