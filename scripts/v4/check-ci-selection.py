"""Require an exact, individually passing pytest inventory from the repo root."""

import atexit
import hashlib
import inspect
import json
import os
import re
import stat
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from collections import Counter
from contextlib import ExitStack, contextmanager, nullcontext
from functools import wraps
from importlib import import_module
from importlib import metadata
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile

import pytest
from iniconfig import IniConfig


INVENTORY = Path("tests/v4/fixtures/ci_required_cases.json")
# Accounting and Migration can run concurrently. Neither producer nor
# verifier may depend on the other job rejecting unreviewed parameter IDs.
REVIEWED_INVENTORY = "7d1339c926e5c32efc1e201a5713a59c6395f36f49a98c5cdee55ba03e82bda1"
GROUPS = {"foundation", "migration", "isolated", "strategy", "commands"}
# Accounting installs the CI-only lock first. These overlapping versions
# must come out at the later build/runtime pins, not the earlier CI pins.
ACCOUNTING_FINAL_VERSIONS = {
    "packaging": "26.3",
    "certifi": "2026.10.23",
    "charset-normalizer": "3.5.2",
    "cryptography": "50.0.2",
    "msgspec": "0.22.0",
    "pyarrow": "22.0.0",
    "PyYAML": "6.0.3",
    "requests": "2.34.2",
}
CHILD_TIMEOUT = 120
BLOCKED_EVENTS = {
    "socket.connect", "socket.bind", "socket.getaddrinfo", "socket.sendto", "socket.sendmsg",
    "subprocess.Popen", "os.system", "sqlite3.connect",
}
CATALOG = {
    "tests/migration/data/BTCUSDT-PERP_5m.csv": "c86d9be380c48f2b75681e5480a67efaff44ec7e3ea41e2639efbc7115f557ec",
    "tests/migration/data/ETHUSDT-PERP_5m.csv": "971244d9419f9329c50ffe30c4971055fb200768839c884aff965904ae87a697",
}


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate inventory key")
    return result


def require_file(path):
    if path.resolve() != path.absolute() or not path.is_file():
        raise ValueError("missing or redirected input")


def load_cases(group, *, hosted=False):
    require_file(INVENTORY)
    payload = INVENTORY.read_bytes()
    if hosted and hashlib.sha256(payload).hexdigest() != REVIEWED_INVENTORY:
        raise ValueError("unreviewed inventory")
    inventory = json.loads(payload.decode("utf-8"), object_pairs_hook=unique_object)
    if not isinstance(inventory, dict) or inventory.keys() != GROUPS:
        raise ValueError("invalid groups")
    for suites in inventory.values():
        if not isinstance(suites, dict) or not suites:
            raise ValueError("empty group")
        for path, names in suites.items():
            if not re.fullmatch(r"tests/(?:[\w-]+/)*test_[\w-]+\.py", path):
                raise ValueError("invalid suite path")
            if not isinstance(names, list) or not names:
                raise ValueError("empty suite")
            for name in names:
                if not isinstance(name, str) or not re.fullmatch(r"test_\w+(?:\[.*\])?", name):
                    raise ValueError("invalid case")
                # ElementTree escapes markup but can serialize characters forbidden by XML 1.0.
                if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", name):
                    raise ValueError("invalid case")
            if len(set(names)) != len(names):
                raise ValueError("duplicate case")

    suites = inventory[group]
    for path in suites:
        require_file(Path(path))
    return suites


class Progress:
    """Separate from gate evidence. Only event codes and inventory indices cross back."""

    def __init__(self, fd, audit):
        self.fd = fd
        self.audit = audit
        self.collection_error = False
        self.clean_phase = None
        with os.fdopen(fd, "rb", closefd=False) as source:
            self.indices = {node: i for i, node in enumerate(json.loads(source.readline()))}

    def emit(self, event, nodeid=""):
        line = f"{event} {self.indices.get(nodeid, -1)}\n".encode("ascii")
        if os.write(self.fd, line) != len(line):
            raise OSError("short report write")

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_itemcollected(self, item):
        # Capture the original before ordinary collection/setup hooks can
        # replace it. A green call report alone does not prove execution.
        node = item.nodeid
        self.emit("collected", node)
        original = item.obj

        @wraps(original)
        def observed(*args, **kwargs):
            result = original(*args, **kwargs)
            # Creating a coroutine is not evidence of synchronous completion.
            # A custom conftest hook can retry a failed body, swallow a
            # phase exception or terminate pytest with a zero status.
            # Preserve reported failures, but withhold untrusted passes.
            if result is None and not self.audit.unreviewed_hooks:
                self.emit("body", node)
            return result

        item.obj = observed
        return (yield)

    def pytest_deselected(self, items):
        for item in items:
            self.emit("deselected", item.nodeid)

    def pytest_collectreport(self, report):
        if report.failed:
            self.collection_error = True
            self.emit("collection_failed", report.nodeid)
        elif report.skipped:
            self.emit("collection_skipped", report.nodeid)

    def pytest_runtest_logstart(self, nodeid):
        self.emit("started", nodeid)

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_makereport(self, item, call):
        # Snapshot the phase before a replacement report can hide an exception.
        self.clean_phase = (item.nodeid, call.when) if call.excinfo is None else None
        return (yield)

    def pytest_runtest_logreport(self, report):
        phase, outcome = report.when, report.outcome
        if phase not in ("setup", "call", "teardown") or outcome not in (
            "passed", "failed", "skipped",
        ):
            raise ValueError("invalid diagnostic outcome")
        # Strict XPASS is a clean call converted to a failure by pytest.
        # Only the fixed classification crosses the diagnostic boundary.
        if phase == "call" and self.clean_phase == (report.nodeid, phase) and (
            (report.passed and hasattr(report, "wasxfail"))
            or (
                report.failed and isinstance(report.longrepr, str)
                and report.longrepr.startswith("[XPASS(strict)]")
            )
        ):
            outcome = "xpass"
        elif hasattr(report, "wasxfail"):
            outcome = "xfail" if report.skipped else "failed"
        elif report.passed and self.clean_phase != (report.nodeid, phase):
            outcome = "failed"
        self.clean_phase = None
        self.emit(f"{phase}_{outcome}", report.nodeid)


class Invocation:
    def __init__(self, log, suites):
        self.log = log
        self.nodes = [f"{path}::{name}" for path, names in suites.items() for name in names]
        self.state = "not_run"

    def start(self):
        self.state = "incomplete"
        self.log.write(json.dumps(self.nodes).encode("ascii") + b"\n")
        self.log.seek(0)
        return self.log.fileno()

    def events(self):
        self.log.seek(0)
        if self.state == "not_run":
            if self.log.read(1):
                raise ValueError("unexpected diagnostic events")
            return
        if self.log.readline() != json.dumps(self.nodes).encode("ascii") + b"\n":
            raise ValueError("invalid diagnostic inventory")
        for line in self.log:
            match = re.fullmatch(rb"([a-z_]+) (-1|0|[1-9][0-9]*)\n", line)
            if not match:
                raise ValueError("invalid diagnostic event")
            event, index = match.groups()
            i = int(index)
            if i >= len(self.nodes) or (event == b"finished" and i != -1):
                raise ValueError("invalid diagnostic index")
            yield event.decode("ascii"), self.nodes[i] if i >= 0 else "<redacted>"

    def summary(self):
        data = {key: [] for key in (
            "collected", "deselected", "passed", "failed", "xpass", "skipped", "errors", "interrupted",
        )}
        available = Counter()
        untrusted = False
        running = finished = False
        active = None
        phases = {}
        for event, node in self.events():
            if finished:
                raise ValueError("events after finish")
            if event == "untrusted":
                untrusted = True
            elif event == "finished":
                # pytest.exit(returncode=1) can finish pytest mid-case.
                if active is not None and self.state == "passed":
                    raise ValueError("unfinished execution")
                finished = True
            elif event == "collected" and not running:
                data["collected"].append(node)
                available[node] += 1
            elif event in ("collection_failed", "collection_skipped") and not running:
                key = "errors" if event == "collection_failed" else "skipped"
                data[key].append({"nodeid": node, "reason": "collection"})
            elif event in ("started", "deselected"):
                if active is not None or not available[node] or (running and event == "deselected"):
                    raise ValueError("unexpected diagnostic selection")
                available[node] -= 1
                if event == "deselected":
                    data["deselected"].append(node)
                else:
                    running = True
                    active = node
                    phases = {}
            elif active != node:
                raise ValueError("missing diagnostic start")
            elif event == "body":
                if phases != {"setup": "passed"}:
                    raise ValueError("unexpected diagnostic body")
                phases["body"] = "passed"
            else:
                phase, _, outcome = event.partition("_")
                if not phases:
                    expected = "setup"
                elif phases["setup"] == "passed" and "call" not in phases:
                    expected = "call"
                else:
                    expected = "teardown"
                if phase != expected or not (
                    outcome in ("passed", "failed", "skipped", "xfail")
                    or (phase == "call" and outcome == "xpass")
                ):
                    raise ValueError("invalid diagnostic sequence")
                phases[phase] = outcome
                if phase == "teardown":
                    self.reconcile(data, node, phases)
                    active = None

        if active is not None:
            data["interrupted"].append(active)
        if untrusted:
            # Hooks may register after even the last body has returned.
            data["errors"].extend(
                {"nodeid": node, "reason": "unverified"} for node in data["passed"]
            )
            data["passed"].clear()
        if self.state == "passed" and (
            not finished or Counter(data["collected"]) != Counter(self.nodes)
            or Counter(data["passed"]) != Counter(self.nodes)
            or any(data[key] for key in ("errors", "skipped", "failed", "xpass", "deselected"))
        ):
            raise ValueError("inconsistent diagnostic results")
        if self.state == "passed":
            # Ordering is not an execution invariant. Canonicalize only
            # after validating the observed multiplicities independently.
            rank = {name: i for i, name in enumerate(self.nodes)}
            data["passed"].sort(key=rank.__getitem__)
            data["collected"].sort(key=rank.__getitem__)
        data["state"] = self.state
        if finished and active is None and self.state != "passed":
            data["state"] = "failed"
        missing = Counter(self.nodes) - Counter(data["collected"])
        data["not_run"] = list((missing + available).elements())
        return data

    @staticmethod
    def reconcile(data, node, phases):
        # One result per execution. A late error outranks a failure, which
        # outranks a skip. Successful teardown is required to credit a pass.
        for phase in ("setup", "teardown"):
            if phases[phase] == "failed":
                data["errors"].append({"nodeid": node, "reason": phase})
                return
        if phases.get("call") in ("failed", "xpass"):
            data[phases["call"]].append(node)
            return
        for phase, outcome in phases.items():
            if outcome in ("skipped", "xfail"):
                reason = "xfail" if outcome == "xfail" else phase
                data["skipped"].append({"nodeid": node, "reason": reason})
                return
        if "body" not in phases:
            data["errors"].append({"nodeid": node, "reason": "unverified"})
        else:
            data["passed"].append(node)

    def render(self, name):
        return self.format_summary(name, self.summary())

    @staticmethod
    def format_summary(name, data):
        state = data["state"]
        lines = [f"{name}: {state}"]
        suite = ET.Element("testsuite", name=name)
        counts = Counter()

        def case(node, tag=None, reason=""):
            test = ET.SubElement(suite, "testcase", name=node, classname=name)
            if tag:
                ET.SubElement(test, tag, message=reason)
                counts[tag] += 1

        for key in ("collected", "deselected", "failed", "xpass", "errors", "skipped", "passed",
                    "interrupted", "not_run"):
            for item in data[key]:
                if isinstance(item, dict):
                    node, reason = item["nodeid"], item["reason"]
                    label = "ERROR" if key == "errors" else "SKIPPED"
                    lines.append(f"{label} [{reason}] {node}")
                    case(node, label.lower(), reason)
                else:
                    lines.append(f"{key.upper()} {item}")
                    if key == "passed":
                        case(item)
                    elif key == "failed":
                        case(item, "failure", "call")
                    elif key == "xpass":
                        case(item, "failure", "xpass")
                    elif key == "interrupted":
                        case(item, "error", key)
                    elif key != "collected":
                        case(item, "skipped", key)
        if state == "incomplete" and not data["interrupted"]:
            case("invocation", "error", state)
        elif state == "failed" and not (
            counts["failure"] or counts["error"] or data["skipped"]
        ):
            case("invocation", "error", state)
        suite.attrib.update(
            tests=str(len(suite)), failures=str(counts["failure"]),
            errors=str(counts["error"]), skipped=str(counts["skipped"]),
        )
        return {
            "json": json.dumps(data) + "\n",
            "txt": "\n".join(lines) + "\n",
            "xml": ET.tostring(suite, encoding="unicode"),
        }


def check_directory(root, directory):
    info = os.fstat(directory)
    if (
        info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700
        or root.resolve(strict=True) != root or not os.path.samestat(info, root.stat())
    ):
        raise ValueError("unsafe report root")


def verify_outputs(root, directory, expected):
    """Recheck the whole local batch, not just the last file written."""
    for name, (original, payload) in expected.items():
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(name, flags, dir_fd=directory), "rb") as source:
            current = os.fstat(source.fileno())
            if (
                not os.path.samestat(original, current)
                or not stat.S_ISREG(current.st_mode)
                or current.st_uid != os.getuid() or current.st_nlink != 1
                or stat.S_IMODE(current.st_mode) != 0o600
                or current.st_size != len(payload)
                or source.read(len(payload) + 1) != payload
            ):
                raise ValueError("report output changed")
    check_directory(root, directory)
    if set(os.listdir(directory)) != expected.keys():
        raise ValueError("report inventory changed")


def checkout_revision():
    # A shallow checkout hides parents from the revision walker, but
    # the locally present commit header still binds the PR head.
    def git(*args):
        return subprocess.check_output(
            ["git", "--no-replace-objects", *args],
            env={"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1", "GIT_NO_LAZY_FETCH": "1"},
            timeout=10, stderr=subprocess.DEVNULL,
        )

    head = git("rev-parse", "--verify", "HEAD").strip().decode("ascii")
    if not re.fullmatch("[a-f0-9]{40}", head):
        raise ValueError("invalid checkout")
    headers = git("cat-file", "commit", head).partition(b"\n\n")[0].split(b"\n")
    if not headers[0].startswith(b"tree "):
        raise ValueError("missing tree")
    tree = headers[0][5:].decode("ascii")
    parents = [line[7:].decode("ascii") for line in headers[1:] if line.startswith(b"parent ")]
    return " ".join([head, tree, *parents])


def dependency_identity(job):
    """Descriptive input/version fingerprints, not installed-file attestation."""
    paths = [".github/workflows/ci.yml"]
    packages = ["pytest", "pluggy", "iniconfig", "pytest-timeout", "PyYAML"]
    if job == "accounting-contract":
        paths.extend([
            "runner/requirements-runtime.lock", "runner/requirements-ntcore-build.lock",
            "nui/manager/requirements.txt", "nautilus_core/pyproject.toml",
        ])
        packages.extend([
            "numpy", "pandas", "nautilus_trader", "psycopg", "psycopg2-binary",
            "alembic", "SQLAlchemy",
        ])
        packages.extend(name for name in ACCOUNTING_FINAL_VERSIONS if name not in packages)
    else:
        packages.extend(["jsonschema", "cryptography"])
    inputs = {}
    for name in paths:
        path = Path(name)
        require_file(path)
        inputs[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    versions = {}
    for name in packages:
        try:
            version = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
        else:
            if not isinstance(version, str) or not version:
                raise ValueError("invalid package version")
            versions[name] = hashlib.sha256(version.encode()).hexdigest()
    return inputs, versions


def receipt_context(raw, group, revision):
    """Validate runner-provided identity against the observed Git checkout."""
    fields = json.loads(raw, object_pairs_hook=unique_object)
    job = "test" if group in ("foundation", "commands") else "accounting-contract"
    patterns = {
        "event": r"push|pull_request", "route": "ordinary", "job": job,
        "head": r"[a-f0-9]{40}", "event_sha": r"[a-f0-9]{40}",
        "run_id": r"[1-9][0-9]{0,19}", "attempt": r"[1-9][0-9]{0,9}",
        "runner_os": "Linux", "arch": "X64|ARM64",
        "image_os": r"ubuntu[0-9]{2}", "image_version": r"[0-9]{8}\.[0-9]{1,5}\.[0-9]{1,5}",
    }
    if not isinstance(fields, dict) or fields.keys() != patterns.keys() or any(
        not isinstance(fields[k], str) or not re.fullmatch(v, fields[k])
        for k, v in patterns.items()
    ):
        raise ValueError("invalid runner metadata")
    objects = revision.split()
    if not 2 <= len(objects) <= 4 or any(
        not re.fullmatch(r"[a-f0-9]{40}", oid) or oid == "0" * 40 for oid in objects
    ):
        raise ValueError("invalid checkout")
    checkout, tree, *parents = objects
    if checkout != fields["event_sha"]:
        raise ValueError("unexpected event checkout")
    if fields["event"] == "push":
        if fields["head"] != checkout:
            raise ValueError("unbound push")
    elif len(parents) != 2 or parents[1] != fields["head"] or len(set(parents + [checkout])) != 3:
        raise ValueError("unbound pull request")
    inputs, versions = dependency_identity(job)
    if job == "accounting-contract" and any(
        versions.get(name) != hashlib.sha256(expected.encode()).hexdigest()
        for name, expected in ACCOUNTING_FINAL_VERSIONS.items()
    ):
        raise ValueError("accounting dependency mismatch")
    if not isinstance(pytest.__version__, str) or not re.fullmatch(
        r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}", pytest.__version__
    ):
        raise ValueError("invalid pytest version")
    return {
        "inputs": inputs, "distributions": versions,
        **fields, "checkout": checkout, "tree": tree, "parents": parents, "group": group,
        "pytest": pytest.__version__, "python": ".".join(map(str, sys.version_info[:3])),
        "inventory": hashlib.sha256(INVENTORY.read_bytes()).hexdigest(),
        "checker": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }


@contextmanager
def private_directory(root, base):
    if root.anchor != "/" or ".." in root.parts:
        raise ValueError("invalid report root")
    for excluded in (Path.cwd(), base):
        if excluded and (root.is_relative_to(excluded) or excluded.is_relative_to(root)):
            raise ValueError("overlapping report root")

    with ExitStack() as stack:
        # Pin every path component without following links, including at creation.
        directory = None
        for part in root.parts:
            directory = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            stack.callback(os.close, directory)
        check_directory(root, directory)
        yield directory


def batches_for(group, suites):
    if group in {"isolated", "strategy"}:
        return {path: {path: names} for path, names in suites.items()}
    return {None: suites}


def receipt(name, contents, context):
    files = {
        f"{name}.{ext}": hashlib.sha256(content.encode("utf-8")).hexdigest()
        for ext, content in contents.items()
    }
    return json.dumps({
        **context, "invocation": name, "files": files,
    }, sort_keys=True) + "\n"


@contextmanager
def diagnostics(root, group, suites, base, context=None):
    with private_directory(root, base) as directory, ExitStack() as stack:
        if os.listdir(directory):
            raise ValueError("nonempty report root")

        reports = {
            key: Invocation(stack.enter_context(TemporaryFile(dir=base)), batch)
            for key, batch in batches_for(group, suites).items()
        }
        try:
            yield reports
        finally:
            if os.listdir(directory):
                raise ValueError("nonempty report root")
            expected = {}
            for number, report in enumerate(reports.values(), 1):
                name = f"{group}-{number:03}"
                contents = report.render(name)
                if context is not None:
                    contents["receipt.json"] = receipt(name, contents, context)
                for ext, content in contents.items():
                    check_directory(root, directory)
                    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                    filename = f"{name}.{ext}"
                    payload = content.encode("utf-8")
                    fd = os.open(filename, flags, 0o600, dir_fd=directory)
                    with os.fdopen(fd, "wb") as output:
                        expected[filename] = (os.fstat(fd), payload)
                        output.write(payload)
            verify_outputs(root, directory, expected)


def failed_summary(directory, name, nodes, passed):
    """Read bounded public JSON only. Never parse runner XML or arbitrary text."""
    def require(condition):
        if not condition:
            raise ValueError("invalid failed diagnostics")

    limit = 512 * 1024

    def check_file(info):
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == 0o600
                and info.st_size <= limit)

    filename = name + ".json"
    before = os.stat(filename, dir_fd=directory, follow_symlinks=False)
    check_file(before)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(filename, flags, dir_fd=directory), "rb") as source:
        info = os.fstat(source.fileno())
        check_file(info)
        require(os.path.samestat(info, before))
        payload = source.read(limit + 1)
        require(len(payload) == info.st_size)
    data = json.loads(payload.decode("utf-8"), object_pairs_hook=unique_object)
    require(isinstance(data, dict) and list(data) == list(passed))
    state = data["state"]
    if state == "passed":
        require(data == passed)
        return data
    if state == "not_run":
        require(data == {key: ("not_run" if key == "state" else nodes if key == "not_run" else [])
                         for key in passed})
        return data

    require(state in ("failed", "incomplete"))
    known = set(nodes)
    outcomes = []
    for key, entries in data.items():
        if key == "state":
            continue
        require(isinstance(entries, list))
        for item in entries:
            if key in ("skipped", "errors"):
                require(isinstance(item, dict) and list(item) == ["nodeid", "reason"])
                item, reason = item["nodeid"], item["reason"]
                if reason == "collection":
                    require(item == "<redacted>")
                    continue
                reasons = (("setup", "teardown", "unverified") if key == "errors"
                           else ("setup", "call", "teardown", "xfail"))
                require(reason in reasons)
            require(isinstance(item, str) and item in known)
            if key not in ("collected", "not_run"):
                outcomes.append(item)
    require(len(data["interrupted"]) <= (1 if state == "incomplete" else 0))
    collected = Counter(data["collected"])
    require(Counter(outcomes) <= collected <= Counter(nodes))
    missing = Counter(nodes) - collected
    available = collected - Counter(outcomes)
    require(data["not_run"] == list((missing + available).elements()))
    return data


def verify_batch(root, group, suites, base, context, *, failure=False):
    """Before retention, require the exact public bytes for the requested mode.

    A report's own hashes cannot authorize its contents. Reconstruct from
    the ordered, reviewed inventory and independently observed checkout.
    This is a disclosure and completeness check, not proof of execution.
    """
    expected = {}
    saw_failure = False
    with private_directory(root, base) as directory:
        batches = batches_for(group, suites)
        for number, batch in enumerate(batches.values(), 1):
            name = f"{group}-{number:03}"
            nodes = [f"{path}::{node}" for path, names in batch.items() for node in names]
            summary = {
                "collected": nodes, "deselected": [], "passed": nodes, "failed": [],
                "xpass": [], "skipped": [], "errors": [], "interrupted": [],
                "state": "passed", "not_run": [],
            }
            if failure:
                summary = failed_summary(directory, name, nodes, summary)
                if saw_failure != (summary["state"] == "not_run"):
                    raise ValueError("invalid stop order")
                saw_failure |= summary["state"] in ("failed", "incomplete")
            contents = Invocation.format_summary(name, summary)
            contents["receipt.json"] = receipt(name, contents, context)
            for ext, content in contents.items():
                filename = f"{name}.{ext}"
                info = os.stat(filename, dir_fd=directory, follow_symlinks=False)
                if not stat.S_ISREG(info.st_mode):
                    raise ValueError("unexpected report type")
                expected[filename] = (info, content.encode("utf-8"))
        if failure and not saw_failure:
            raise ValueError("missing failure")
        verify_outputs(root, directory, expected)


class Selection:
    def __init__(self):
        self.collected = Counter()
        self.passed = Counter()
        self.invalid = False

    def pytest_configure(self, config):
        # -o prevents option injection at startup but also masks config.getini().
        path = config.inipath
        if path is None:
            return
        if path.suffix == ".toml":
            data = tomllib.loads(path.read_text(encoding="utf-8"))
            if path.name == "pyproject.toml":
                data = data.get("tool", {})
            section = data.get("pytest", {})
            options = section.get("ini_options", section).get("addopts", "")
        else:
            section = "tool:pytest" if path.suffix == ".cfg" else "pytest"
            options = IniConfig(path).get(section, "addopts", default="")
        if options not in ("", "--strict-markers"):
            raise pytest.UsageError("unsupported pytest config addopts")

    def pytest_itemcollected(self, item):
        self.collected[item.nodeid] += 1

    def pytest_deselected(self, items):
        if items:
            self.invalid = True

    def pytest_collectreport(self, report):
        if not report.passed:
            self.invalid = True

    def pytest_runtest_logreport(self, report):
        if not report.passed or hasattr(report, "wasxfail"):
            self.invalid = True
        elif report.when == "call":
            self.passed[report.nodeid] += 1


def ci_basetemp():
    # Accept the CI environment form only. Never forward arbitrary pytest arguments.
    options = os.environ.pop("PYTEST_ADDOPTS", "").split()
    if options[-2:] == ["-p", "no:cacheprovider"]:
        options = options[:-2]
    if not options:
        return None
    if len(options) == 1 and options[0].startswith("--basetemp="):
        base = Path(options[0].split("=", 1)[1])
    elif len(options) == 2 and options[0] == "--basetemp":
        base = Path(options[1])
    else:
        raise ValueError("unsupported options")
    if not base.is_absolute() or base.resolve() != base or not base.is_dir():
        raise ValueError("invalid basetemp")
    info = base.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("unsafe basetemp")
    return base


class ExecutionAudit(Selection):
    def __init__(self, expected=None):
        super().__init__()
        self.expected = Counter(expected) if expected is not None else None
        self.finished = False
        self.finish_returned = False
        self.interrupted = False
        self.unreviewed_hooks = False
        self.untrusted_finish = False
        self.progress = None
        self.attempted = Counter()
        self.executed = Counter()
        self.setup = Counter()
        self.teardown = Counter()

    def complete(self):
        return self.finished and not self.invalid and self.attempted == self.collected and (
            self.collected == self.setup == self.executed == self.passed == self.teardown
        )

    def pytest_plugin_registered(self, plugin, manager):
        # Reviewed conftests provide fixtures only. A plugin module or an
        # instance registered by a fixture can swallow phase exceptions.
        if plugin is self or type(plugin) is Progress:
            return
        module = plugin.__name__ if inspect.ismodule(plugin) else type(plugin).__module__
        if not module.startswith("_pytest.") and (
            manager.get_hookcallers(plugin) or getattr(plugin, "pytest_plugins", ())
        ):
            self.unreviewed_hooks = True
            self.untrusted_finish |= any(
                hook.name == "pytest_sessionfinish" for hook in manager.get_hookcallers(plugin) or ()
            )
            if self.progress is not None:
                self.progress.emit("untrusted")
            self.invalid = True

    def pytest_keyboard_interrupt(self, excinfo):
        # pytest.exit can request status zero, even after the last item.
        self.interrupted = True
        self.invalid = True

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_sessionfinish(self, session, exitstatus):
        result = yield
        self.finish_returned = True
        self.finished = exitstatus == pytest.ExitCode.OK
        return result

    def pytest_collection_finish(self, session):
        options = session.config.option
        if (
            options.collectonly or options.keyword or options.markexpr
            or options.deselect or options.runxfail
        ):
            self.invalid = True
        if self.expected is not None and (
            self.invalid or self.collected != self.expected
            or Counter(item.nodeid for item in session.items) != self.expected
        ):
            self.invalid = True
            raise pytest.UsageError("unexpected isolated family collection")

    @pytest.hookimpl(tryfirst=True)
    def pytest_itemcollected(self, item):
        super().pytest_itemcollected(item)
        # A hook can replace or bypass the test and still get a passing call
        # report. Observe the collected function before setup can replace it.
        test = item.obj
        nodeid = item.nodeid

        @wraps(test)
        def observed(*args, **kwargs):
            self.attempted[nodeid] += 1
            result = test(*args, **kwargs)
            # These reviewed cases are synchronous pytest tests. Returning a
            # coroutine or generator does not mean its body ran.
            if result is not None:
                self.invalid = True
                return result
            self.executed[nodeid] += 1
            return result

        item.obj = observed

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_makereport(self, item, call):
        # Record exceptions before another hook can rewrite a report.
        if call.excinfo is not None:
            self.invalid = True
        return (yield)

    def pytest_runtest_logreport(self, report):
        super().pytest_runtest_logreport(report)
        if report.when == "setup":
            self.setup[report.nodeid] += 1
        elif report.when == "teardown":
            self.teardown[report.nodeid] += 1
        elif report.when != "call":
            self.invalid = True


def run_pytest(suites, base, audit, progress_fd=None):
    args = [
        "-q", "-ra", "-p", "no:cacheprovider", "--rootdir=.",
        "-o", "addopts=", "--strict-markers",
    ]
    # Pytest clears its basetemp. Give it a disposable child, never the CI root.
    with TemporaryDirectory(dir=base) if base else nullcontext() as tmp:
        if tmp:
            args.append(f"--basetemp={tmp}/pytest")
        if progress_fd is None:
            return pytest.main([*args, *suites], plugins=[audit])
        progress = Progress(progress_fd, audit)
        audit.progress = progress
        status = pytest.main([*args, *suites], plugins=[audit, progress])
        if (
            audit.finish_returned and not audit.untrusted_finish
            and (not audit.interrupted or progress.collection_error)
        ):
            progress.emit("finished")
        return status


def evidence(nodeids):
    return json.dumps(sorted(nodeids)).encode("ascii")


def guard_psycopg2(driver, block):
    def deny(*args, **kwargs):
        block("psycopg2.connect")

    # Keep the connection type subclassable for extras and mock specs.
    connection = driver.extensions.connection
    if isinstance(connection, type):
        class GuardedConnection(connection):
            __new__ = staticmethod(deny)

        connection = GuardedConnection
    else:
        connection = deny

    driver.connect = driver._connect = deny
    driver.extensions.connection = connection
    native = getattr(driver, "_psycopg", None)
    if native is not None:
        native._connect = deny
        native.connection = connection


def guard_psycopg(driver, block):
    def deny(*args, **kwargs):
        block("psycopg.connect")

    def deny_async(*args, **kwargs):
        block("psycopg.AsyncConnection.connect")

    # Block at invocation, even if never awaited. Keep patch()'s AsyncMock
    # detection intact; Python 3.11 predates inspect.markcoroutinefunction.
    if hasattr(inspect, "markcoroutinefunction"):
        inspect.markcoroutinefunction(deny_async)
    else:
        import asyncio

        deny_async._is_coroutine = asyncio.coroutines._is_coroutine

    # The module-level connect alias is already bound at import time.
    driver.connect = deny
    driver.Connection.connect = classmethod(deny)
    driver.AsyncConnection.connect = classmethod(deny_async)


def guard_postgres(block):
    # libpq can open sockets without emitting Python socket audit events.
    # Only a missing spec is optional; even ModuleNotFoundError from inside
    # an installed package must stop collection.
    for name, install in (("psycopg2", guard_psycopg2), ("psycopg", guard_psycopg)):
        try:
            if find_spec(name) is not None:
                install(import_module(name), block)
        except Exception:
            return f"CI selection: could not guard {name}"
    return None


def guard_isolated(fd, blocked):
    def block(event):
        # Tripwire for accidental I/O, not a sandbox. Invalidate the record
        # even if the caller catches the exception or runs during shutdown.
        if event not in blocked:
            blocked.add(event)
            os.write(fd, b"!")
        raise PermissionError(event)

    def guard(event, args):
        if event in BLOCKED_EVENTS:
            block(event)

    sys.addaudithook(guard)
    return guard_postgres(block)


def selection_child(*, isolated, expected=None):
    _, script, group, base, descriptor, progress, *paths = sys.argv
    sys.argv = [script, group]
    fd = int(descriptor)
    blocked = set()
    proof = None

    # Register before drivers or tests: their shutdown handlers run first (LIFO).
    # An os._exit(0) there must leave the parent without proof.
    @atexit.register
    def publish():
        if proof is not None and not blocked:
            os.write(fd, proof)

    if isolated:
        error = guard_isolated(fd, blocked)
        if error:
            return error
    audit = ExecutionAudit(expected)
    status = run_pytest(paths, base or None, audit, int(progress) if progress else None)
    if blocked:
        return "CI selection: blocked " + ", ".join(sorted(blocked))
    if status or not audit.complete():
        return 1
    proof = evidence(audit.passed.elements())
    return 0


def run_child(suites, base, report, *, isolated, families_only=False):
    # Internal bootstrap only: the checker CLI never accepts a path or subset.
    targets = list(suites)
    if families_only:
        if not isolated or report is not None:
            raise ValueError("family selection requires isolated execution")
        families = sorted({
            f"{path}::{name.partition('[')[0]}" for path, names in suites.items() for name in names
        })
        targets = ["--noconftest", *families]
    expected = evidence(f"{path}::{name}" for path, names in suites.items() for name in names)
    bootstrap = "import os, sys\n"
    # Supply exact IDs as data, independently of the family targets. The
    # child must reject inventory drift before entering the first fixture.
    inventory = (expected.decode("ascii"),) if families_only else ()
    if families_only:
        bootstrap += "import json\nreviewed = json.loads(sys.argv.pop(1))\n"
    if not isolated:
        # Ordinary pytest previously ran in the script, not with -c's cwd entry.
        bootstrap += (
            "if not sys.flags.safe_path:\n"
            "    sys.path[0] = os.path.dirname(os.path.realpath(sys.argv[1]))\n"
        )
    bootstrap += (
        "import runpy\n"
        "child = runpy.run_path(sys.argv[1])['selection_child']\n"
        f"sys.exit(child(isolated={isolated}, expected={'reviewed' if families_only else 'None'}))"
    )
    # A new private descriptor per child keeps pytest output separate.
    # An exit code of zero alone (including os._exit(0)) proves nothing.
    with TemporaryFile(dir=base) as record:
        fd = record.fileno()
        extra = (report.start(),) if report else ()
        result = subprocess.run(
            [sys.executable, "-B", "-c", bootstrap, *inventory, __file__, sys.argv[1], str(base or ""),
             str(fd), str(extra[0]) if extra else "", *targets],
            pass_fds=(fd, *extra), stdin=subprocess.DEVNULL, timeout=CHILD_TIMEOUT,
        )
        record.seek(0)
        if result.returncode or record.read(len(expected) + 1) != expected:
            return False
    if report:
        report.state = "passed"
    return True


def run_isolated(suites, base, reports):
    for path, names in suites.items():
        try:
            if not run_child({path: names}, base, reports.get(path), isolated=True):
                return f"CI selection: isolated execution failed for {path}"
        except subprocess.TimeoutExpired:
            return f"CI selection: isolated execution timed out for {path}"
        except OSError:
            return f"CI selection: isolated child error for {path}"
    return 0


def main():
    failure = len(sys.argv) == 3 and sys.argv[1] == "--inspect-failure"
    verify = failure or (len(sys.argv) == 3 and sys.argv[1] == "--verify-reports")
    if (not verify and len(sys.argv) != 2) or sys.argv[-1] not in GROUPS:
        return "CI selection: usage: check-ci-selection.py " + "|".join(sorted(GROUPS))
    group = sys.argv[-1]
    try:
        suites = load_cases(group, hosted=verify or "NT_V4_REPORT_CONTEXT" in os.environ)
    except (OSError, ValueError, RuntimeError):
        return "CI selection: invalid inventory or missing suite"
    # Migration fixtures can regenerate a missing or truncated CSV. Reject
    # drift before any collection hook or fixture can repair the evidence.
    if group == "migration":
        try:
            for source, digest in CATALOG.items():
                path = Path(source)
                require_file(path)
                if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                    raise ValueError("catalog drift")
        except (OSError, ValueError, RuntimeError):
            return "CI selection: missing or invalid committed catalog"
    try:
        base = ci_basetemp()
    except (OSError, ValueError, RuntimeError):
        return "CI selection: unsupported PYTEST_ADDOPTS or unsafe basetemp"
    if os.environ.get("PYTEST_PLUGINS"):
        return "CI selection: unsupported PYTEST_PLUGINS"
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"

    def execute(reports):
        if group in {"isolated", "strategy"}:
            return run_isolated(suites, base, reports)
        return run_ordinary(suites, base, reports.get(None))

    root = os.environ.pop("NT_V4_REPORT_ROOT", None)
    raw = os.environ.pop("NT_V4_REPORT_CONTEXT", None)
    if verify and (not root or not raw):
        return "CI selection: report identity and directory required"
    if root is None:
        return execute({}) if raw is None else "CI selection: missing report directory"
    context = None
    if raw is not None:
        try:
            context = receipt_context(raw, group, checkout_revision())
            if context["inventory"] != REVIEWED_INVENTORY:
                raise ValueError("inventory changed")
        except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
            return "CI selection: invalid report identity"
    try:
        if verify:
            verify_batch(Path(root), group, suites, base, context, failure=failure)
            if failure:
                print("CI selection: diagnostic only; batch did not pass", file=sys.stderr)
                return 3
            return 0
        with diagnostics(Path(root), group, suites, base, context) as reports:
            return execute(reports)
    except (OSError, ValueError, RuntimeError):
        return "CI selection: unsafe report root or report write failed"


def run_ordinary(suites, base, report):
    try:
        if run_child(suites, base, report, isolated=False):
            return 0
    except subprocess.TimeoutExpired:
        return "CI selection: ordinary execution timed out"
    except OSError:
        return "CI selection: ordinary child error"
    return "CI selection: required cases did not each collect and pass exactly once"


if __name__ == "__main__":
    sys.exit(main())
