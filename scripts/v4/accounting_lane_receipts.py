"""Offline comparison for the five ordinary Accounting release-lane selections.

Input: exactly five redacted NTV4_LANE lines from one trusted job, in log
order. This compares reported pytest outcomes, not the authenticity of logs.
"""

import hashlib
import re
import sys


# SHA-256 of sorted full pytest IDs, one LF per ID, no deduplication.
# Pinned independently of the observed results. Review both membership
# and overlap with test_accounting_report_pair before changing any pin.
ISOLATED = "cfe8da33440bd26fc79f59b4af2c63d0904033ae3378c349749dffa1d0b14cfa"
BROAD = "a2fa25f9285f568a34b254539adb0fc7091f3d31ff28235ba9d914a0cc214ed5"
REUSE = "26f46b75768c1b82af089635481b6a7fb89c42d06b9d57bb096f55eadbbe6dfb"
FILTERED = "fb301e2aa7d06008c2eec1834974873b1bd1d3baff4c41b69ce5e76a0667dd48"
EMPTY = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
EXPECTED = (
    ("reuse", REUSE, FILTERED),    # standalone: 3 passed, 101 deselected
    ("phase1", BROAD, ISOLATED),   # Phase 1: 97 passed, 7 deselected
    ("phase1", REUSE, FILTERED),   # Phase 1 reuse
    ("isolated", ISOLATED, EMPTY), # 7 explicitly targeted
    ("phase2", REUSE, FILTERED),   # Phase 2 reuse
)


def matches(args, stream):
    if len(args) != 4:
        return False
    event, run, attempt, checkout = args
    if (event not in ("push", "pull_request")
            or not all(re.fullmatch(r"[1-9][0-9]{0,19}", s) for s in (run, attempt))
            or not re.fullmatch(r"[a-f0-9]{40}", checkout) or checkout == "0" * 40):
        return False

    context = hashlib.sha256("\0".join(args).encode()).hexdigest()
    for role, passed, omitted in EXPECTED:
        line = stream.readline(300)
        match = re.fullmatch(rb"NTV4_LANE ([a-f0-9]{64}) ([a-f0-9]{64}) ([a-f0-9]{64}) ([a-f0-9]{64})\n", line)
        if not match:
            return False
        binding, step, actual, excluded = match.groups()
        if (binding, actual, excluded) != (context.encode(), passed.encode(), omitted.encode()):
            return False
        if step != hashlib.sha256(role.encode()).hexdigest().encode():
            return False
    return not stream.read(1)


if __name__ == "__main__":
    if not matches(sys.argv[1:], sys.stdin.buffer):
        print("accounting: unmatched lane reports", file=sys.stderr)
        sys.exit(1)
    print("Accounting: 104 distinct passes (97 broad + 7 isolated); 3 reuse sets matched")
