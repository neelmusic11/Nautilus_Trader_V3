"""Compare ordinary Actions projections offline without authenticating their origin."""

import hashlib
import json
import re
import sys
from datetime import datetime


REPOSITORY = "neelmusic11/Nautilus_Trader_V3"
BRANCH = "codex/nt-v4-m2b1-validation"
M2B_WORKFLOW = "59f45b16e88e31dd093960a6b9c24080949e368236b0c8510a403772e3693a8f"
REPORT_WORKFLOWS = {
    "9867cc1dce5705c4b0c3f629c1244bf1aab32a5342268795289a1ddffd8eb394",
    M2B_WORKFLOW,
}
WORKFLOWS = REPORT_WORKFLOWS | {
    "5ba25b2bd4fd0a008be01f5011abbc9591f92841161bd20f0d564993099eff09",
    "f6cb65b43c1e667198de09ca91ed007f2aa76fae9bd2fa514f6359bea42d30b2",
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


# Reviewed inventory SHA-256 -> isolated report file count.
ISOLATED_FILES = {
    "05d7f6158d65c4226af65fb9e31a48cabc6a443e9b6e2ef333b8d4d6e0d9fe49": 136,
    "eb5af6137558d9f214d8e4589ec9e9bcd8753e2dd235ca5a940f09aaf34626c3": 140,
    "7d1339c926e5c32efc1e201a5713a59c6395f36f49a98c5cdee55ba03e82bda1": 144,
}
UPLOAD_ACTION = "ea165f8d65b6e75b540449e92b4886f43607fa02"


def utc(value):
    require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value))
    return datetime.fromisoformat(value)


def check_uploads(report, packet, inventory, checked, ids, digests):
    # The caller independently supplies attempt-scoped API and upload projections.
    total, listed, records, uploads = packet
    require(type(total) is type(listed) is int and total == listed >= 3)
    require(isinstance(records, list) and isinstance(uploads, list) and len(records) == len(uploads) == 3)
    expected = (
        ("test-foundation-commands", "Migration test suite", 8),
        ("accounting-contract-isolated", "Accounting release contract", ISOLATED_FILES[inventory]),
        ("accounting-contract-strategy-migration", "Accounting release contract", 8),
    )
    by_name = {row[1]: row for row in records}
    jobs = {job["name"]: job["id"] for job in report["jobs"]}
    verified = []
    now = utc(checked)
    for (suffix, job, count), observation in zip(expected, uploads, strict=True):
        name = f"nt-v4-{report['run']}-{report['attempt']}-{suffix}"
        row = by_name[name]
        artifact, _, run, head, size, digest, expired, created, expires = row
        require(type(artifact) is int and 0 < artifact < 2**63 and artifact not in ids)
        require(type(run) is int and run == report["run"] and head == report["head"])
        require(type(size) is int and size > 0 and expired is False)
        require(re.fullmatch("sha256:[a-f0-9]{64}", digest) and digest not in digests)
        require(digest[7:] != "0" * 64)
        start, end = utc(created), utc(expires)
        # The service can allocate expiry shortly before publishing the artifact.
        require(start <= now < end and 86340 <= (end - start).total_seconds() <= 86400)
        require(observation == [jobs[job], UPLOAD_ACTION, name, count, artifact, digest[7:]])
        require(all(type(observation[i]) is int for i in (0, 3, 4)))
        ids.add(artifact)
        digests.add(digest)
        verified.append(row)
    report.update(uploads=verified, inventory_sha256=inventory, checked_at=checked)


def check_migration(report, packet):
    # Independently projected result rows, not raw logs or test-supplied paths.
    run, attempt, head, job, step, start, end, rows = packet
    migration, = (j for j in report["jobs"] if j["name"] == "Migration test suite")
    require(all(type(n) is int for n in (run, attempt, job, step)))
    require([run, attempt, head, job, step] ==
            [report["run"], report["attempt"], report["head"], migration["id"], 22])
    require([22, "Run static-only migration tests", "success", "ordinary"] in migration["steps"])
    first, last = utc(start), utc(end)
    require(isinstance(rows, list) and len(rows) == 138)
    previous = ""
    names = []
    for index, (timestamp, node, outcome, percent) in enumerate(rows, 1):
        require(re.fullmatch(r".{19}\.[0-9]{7}Z", timestamp))
        require(first <= utc(timestamp[:19] + "Z") <= last and timestamp >= previous)
        previous = timestamp
        require(outcome == "PASSED" and type(percent) is int and percent == index * 100 // 138)
        require(isinstance(node, str) and node.isprintable())
        names.append(node)
    require(hashlib.sha256(("\n".join(names) + "\n").encode()).hexdigest() ==
            "ecef429e956db70750aba8b108293414890fba599b72009d0f9409cd436d8a02")
    report["migration"] = packet


def main():
    try:
        head, workflow, *ids = sys.argv[1:7]
        extra = sys.argv[7:]
        require(re.fullmatch("[0-9a-f]{40}", head) and workflow in WORKFLOWS)
        require(all(re.fullmatch("[1-9][0-9]{0,17}", s) for s in ids))
        push, push_attempt, pr, pr_attempt = map(int, ids)
        require(push != pr)
        raw = sys.stdin.buffer.read(131073)
        require(len(raw) <= 131072)
        a, b, c, d, *packets = (json.loads(line) for line in raw.decode().splitlines())
        seen = set()
        reports = [
            attempt_record(a, b, "push", head, workflow, push, push_attempt, seen),
            attempt_record(c, d, "pull_request", head, workflow, pr, pr_attempt, seen),
        ]
        if extra or packets:
            require(len(packets) == 2)
            require(workflow in REPORT_WORKFLOWS)
            if extra == ["--migration"]:
                for report, packet in zip(reports, packets, strict=True):
                    check_migration(report, packet)
            else:
                flag, inventory, checked = extra
                require(flag == "--uploads")
                if workflow == M2B_WORKFLOW:
                    require(inventory == "7d1339c926e5c32efc1e201a5713a59c6395f36f49a98c5cdee55ba03e82bda1")
                artifacts, digests = set(), set()
                for report, packet in zip(reports, packets, strict=True):
                    check_uploads(report, packet, inventory, checked, artifacts, digests)
    except (ValueError, TypeError, KeyError, IndexError, RecursionError):
        print("ordinary CI: metadata mismatch", file=sys.stderr)
        return 1
    print(json.dumps(reports, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
