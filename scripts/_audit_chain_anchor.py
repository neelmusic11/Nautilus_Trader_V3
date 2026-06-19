#!/usr/bin/env python3
"""SEC-007 follow-up — external head-anchor check for the nui_audit_log hash chain.

`verify_audit_chain()` (postgres/init/47_audit_hash_includes_id.sql) walks the
chain in id order and recomputes every row hash, so it catches in-place edits
that are NOT re-chained. Its documented blind spot (header §RESIDUAL LIMITS) is
deletion of recent rows ("tail-truncation"): the remaining prefix is a shorter,
internally-valid chain that verify reports clean. Detecting that needs state
held OUTSIDE the audited table.

This helper is that external state. On every clean run the verifier records the
current chain head — (max_id, row_count, head_hash) — as one append-only JSONL
line in an anchor file. On the next run it compares the new head against the
last recorded anchor and FAILS (exit 3) on any of:

  * max_id regressed                 → newest rows deleted (truncation)
  * row_count regressed              → rows deleted anywhere
  * max_id unchanged, head_hash      → the head row was rewritten + re-chained
    changed                            in place (no truncation)
  * the row at the PREVIOUS anchored → continuity break at the anchor point:
    max_id no longer has the           catches delete-and-refill (delete the
    previously-anchored hash            tail, let normal traffic add new rows so
    (--prev-id-hash-now)                max_id/count recover) and rewrite of the
                                        old head — neither moves max_id/count

HONEST SCOPE (do not overstate — see init 47 §RESIDUAL LIMITS). This raises the
bar against (a) accidental truncation/restore and (b) an attacker with only
DELETE on nui_audit_log. It is NOT a defense against a host-level superuser /
full-DB compromise: that attacker can also rewrite this plaintext anchor file
(it is unsigned and lives on the same host the DB does), so they can truncate
the chain AND fix the anchor in one go. Real assurance against that case needs
the anchor shipped off-host append-only or cryptographically signed with a key
the DB host does not hold — tracked as further SEC-007 hardening, NOT built
here. What IS built here closes the two deferred bullets honestly: verify is now
scheduled (tamper-evidence no longer latent) and the common truncation/refill
cases are caught.

Pure stdlib, no DB access — the verifier script gathers the head numbers and
passes them in, so this logic is unit-testable without Postgres.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


# The anchor is append-only and grows ~one ~120-byte record/night (a SHA-256
# hex head_hash dominates each line). Reading only the tail keeps per-run memory
# bounded without a fragile hand-rolled multi-block reverse scan: a single
# fixed read of the last TAIL_BYTES covers many thousands of records, and an
# anchor line can never approach that size. If a line ever did exceed it the
# result would fail to parse → read_last_anchor reports tail_corrupt (a loud
# false alarm), never a silent wrong-line.
_TAIL_BYTES = 65536


def _read_last_nonempty_line(anchor_file: Path) -> str | None:
    """Return the last non-blank line, reading at most _TAIL_BYTES from the end.
    Returns None if the file is absent or has no non-blank content."""
    if not anchor_file.exists():
        return None
    with anchor_file.open("rb") as f:
        f.seek(0, os.SEEK_END)
        end = f.tell()
        if end == 0:
            return None
        f.seek(max(0, end - _TAIL_BYTES))
        tail = f.read()
    nonblank = [ln for ln in tail.split(b"\n") if ln.strip()]
    if not nonblank:
        return None
    return nonblank[-1].decode("utf-8", errors="replace")


def read_last_anchor(anchor_file: Path) -> tuple[dict | None, bool]:
    """Return (last_anchor, tail_corrupt).

    last_anchor is the most recent VALID anchor record (or None if none exists).
    tail_corrupt is True when the trailing non-blank line failed to parse — H2:
    we must NOT silently regress to an older anchor, because a corrupted/garbled
    most-recent line could itself be tamper-evasion. The caller alerts on it."""
    last_line = _read_last_nonempty_line(anchor_file)
    if last_line is None:
        return None, False
    try:
        rec = json.loads(last_line)
    except json.JSONDecodeError:
        return None, True  # trailing line corrupt → signal, do not regress
    if isinstance(rec, dict) and "max_id" in rec and "row_count" in rec:
        return rec, False
    return None, True


def check(
    prev: dict | None,
    max_id: int,
    row_count: int,
    head_hash: str,
    prev_id_hash_now: str | None = None,
) -> tuple[bool, str]:
    """Compare the current head against the previous anchor.
    Returns (ok, reason); ok=True (reason='') means no violation, including the
    first-ever run (prev is None)."""
    if prev is None:
        return True, ""
    p_max = int(prev["max_id"])
    p_count = int(prev["row_count"])
    p_hash = str(prev.get("head_hash", ""))

    if max_id < p_max:
        return False, f"tail-truncation: max_id regressed {max_id} < {p_max} (anchor)"
    if row_count < p_count:
        return False, f"row deletion: row_count regressed {row_count} < {p_count} (anchor)"
    if max_id == p_max and head_hash != p_hash:
        return False, (
            f"head rewrite/re-chain: id {max_id} unchanged but head_hash "
            f"changed {p_hash[:12]}…→{head_hash[:12]}… (anchor)"
        )
    # Continuity at the previous anchor point (M1: catches delete-and-refill and
    # rewrite of the old head, neither of which moves max_id/row_count). The
    # verifier passes the CURRENT hash of the row whose id == prev max_id; if
    # that row was deleted it is '' , if rewritten the hash differs.
    if prev_id_hash_now is not None and p_hash and prev_id_hash_now != p_hash:
        if prev_id_hash_now == "":
            return False, (
                f"continuity break: previously-anchored row id {p_max} is GONE "
                f"(delete-and-refill / truncation masked by new rows)"
            )
        return False, (
            f"continuity break: previously-anchored row id {p_max} hash changed "
            f"{p_hash[:12]}…→{prev_id_hash_now[:12]}… (in-place rewrite)"
        )
    return True, ""


def append_anchor(anchor_file: Path, ts: str, max_id: int, row_count: int, head_hash: str) -> None:
    """Append one anchor record durably (H3: flush+fsync so a crash/full-disk
    mid-append cannot leave a torn final line that read_last_anchor then trips
    on). Append-only — never rewrites earlier lines."""
    anchor_file.parent.mkdir(parents=True, exist_ok=True)
    rec = {"ts": ts, "max_id": max_id, "row_count": row_count, "head_hash": head_hash}
    with anchor_file.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, separators=(",", ":")) + "\n")
        f.flush()
        os.fsync(f.fileno())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="SEC-007 audit-chain head-anchor check")
    ap.add_argument("--anchor-file", required=True, type=Path)
    ap.add_argument("--print-prev-max-id", action="store_true",
                    help="print the previous anchor's max_id (for the verifier's continuity query) and exit")
    ap.add_argument("--max-id", type=int)
    ap.add_argument("--row-count", type=int)
    ap.add_argument("--head-hash", default="")
    ap.add_argument("--prev-id-hash-now", default=None,
                    help="current row_hash of the row whose id == previous anchored max_id ('' if gone)")
    ap.add_argument("--ts", default="", help="ISO-8601 UTC timestamp for the new anchor record")
    ap.add_argument("--update", action="store_true",
                    help="append the new anchor on a clean check (the verifier passes this)")
    args = ap.parse_args(argv)

    prev, tail_corrupt = read_last_anchor(args.anchor_file)

    if args.print_prev_max_id:
        # Used by the verifier BEFORE its DB query. A corrupt tail must surface
        # as an error here too, not a silent empty (which would skip continuity).
        if tail_corrupt:
            print("anchor tail line corrupt", file=sys.stderr)
            return 3
        if prev is not None:
            print(int(prev["max_id"]))
        return 0

    if tail_corrupt:
        print("anchor tail line corrupt — refusing to regress to an older anchor", file=sys.stderr)
        return 3

    if args.max_id is None or args.row_count is None:
        print("--max-id and --row-count are required", file=sys.stderr)
        return 2

    ok, reason = check(prev, args.max_id, args.row_count, args.head_hash, args.prev_id_hash_now)
    if not ok:
        print(reason, file=sys.stderr)
        return 3
    if args.update:
        append_anchor(args.anchor_file, args.ts, args.max_id, args.row_count, args.head_hash)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
