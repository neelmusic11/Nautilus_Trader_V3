"""Reconcile two ordinary Actions step projections offline, not pytest outcomes."""

import hashlib
import json
import re
import sys


REPOSITORY = "neelmusic11/Nautilus_Trader_V3"
BRANCH = "codex/nt-v4-m2b1-validation"
WORKFLOWS = {
    "5ba25b2bd4fd0a008be01f5011abbc9591f92841161bd20f0d564993099eff09",
    "f6cb65b43c1e667198de09ca91ed007f2aa76fae9bd2fa514f6359bea42d30b2",
    "9867cc1dce5705c4b0c3f629c1244bf1aab32a5342268795289a1ddffd8eb394",
}
# Workflow count, static-only and M2A-only step numbers, SHA-256 of
# LF-joined ordered step names (including runner setup/post/completion).
POLICY = {
    "Classify baseline v2 CI route": (
        5, (), (), "ce7232c37888f89ac49cd4f9145e31f53c631ed9510aec5e19cb9b4e741f8ae3",
    ),
    "Lint scripts + compose": (
        10, (3, 4, 7, 8), (6,), "e2fcea0a8c8ceeae454a57eb23cc5142e6dbbfd39df701bbcaa7dd707901663f",
    ),
    "Migration test suite": (
        25, (3, 4, 14, 16, 20, 21), (26,),
        "d156d1daf40a5bffc021d27f5b0fb389af7a5bdc3440ee22ba6058cbf1f4ac9c",
    ),
    "Accounting release contract": (
        35, (4, 5, 7, 9, 14, 15, 20, 21, 22), (3,),
        "94420e13606661ffd2bab4eeee750fecef331dadbb2af9b63fd2a18ce9a78a97",
    ),
    "m2b-fixture-contract": (
        9, (), (), "4dafe3352ca111a81b5c7018d7558ce4861a82863000b4dc529956ceed6b3a88",
    ),
}


def require(valid):
    if not valid:
        raise ValueError


def decisions(job, steps):
    count, static, m2a, fingerprint = POLICY[job]
    last = 2 * count + 3
    # Runner-generated post steps have a gap before their contiguous suffix.
    suffix = last + 1 - (len(steps) - count - 1)
    numbers = [*range(1, count + 2), *range(suffix, last + 1)]
    result = []
    for expected, (number, name, status, conclusion) in zip(numbers, steps, strict=True):
        require(type(number) is int and number == expected and status == "completed")
        require(isinstance(name, str) and name.isprintable() and name)
        route = "ordinary" if 2 <= number <= count + 1 else "runner"
        if number in static:
            route = "static_route"
        if number in m2a:
            route = "m2a_route"
        require(conclusion == ("skipped" if number in static + m2a else "success"))
        result.append([number, name, conclusion, route])
    names = "\n".join(step[1] for step in result)
    require(hashlib.sha256(names.encode()).hexdigest() == fingerprint)
    return result


def attempt_record(info, listing, event, head, workflow, run, attempt, seen):
    require(info == [run, event, 266198676, ".github/workflows/ci.yml", BRANCH,
                     head, attempt, REPOSITORY, REPOSITORY, "completed", "success"])
    require(type(info[0]) is type(info[2]) is type(info[6]) is int)
    total, jobs = listing
    require(type(total) is int and total == len(jobs) == len(POLICY))
    checked = {}
    for job_id, source, number, sha, name, status, conclusion, steps in jobs:
        require(type(job_id) is int and 0 < job_id < 2**63 and job_id not in seen)
        require(type(source) is type(number) is int and (source, number, sha) == (run, attempt, head))
        require(name not in checked and (status, conclusion) == ("completed", "success"))
        seen.add(job_id)
        checked[name] = {"id": job_id, "name": name, "steps": decisions(name, steps)}
    return {"run": run, "attempt": attempt, "event": event, "head": head,
            "workflow_sha256": workflow, "jobs": [checked[k] for k in POLICY]}


def main():
    try:
        head, workflow, *ids = sys.argv[1:]
        require(re.fullmatch("[0-9a-f]{40}", head) and workflow in WORKFLOWS)
        require(all(re.fullmatch("[1-9][0-9]{0,17}", s) for s in ids))
        push, push_attempt, pr, pr_attempt = map(int, ids)
        require(push != pr)
        raw = sys.stdin.buffer.read(131073)
        require(len(raw) <= 131072)
        a, b, c, d = (json.loads(line) for line in raw.decode().splitlines())
        seen = set()
        reports = [
            attempt_record(a, b, "push", head, workflow, push, push_attempt, seen),
            attempt_record(c, d, "pull_request", head, workflow, pr, pr_attempt, seen),
        ]
    except (ValueError, TypeError, KeyError, RecursionError):
        print("ordinary CI: metadata mismatch", file=sys.stderr)
        return 1
    print(json.dumps(reports, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
