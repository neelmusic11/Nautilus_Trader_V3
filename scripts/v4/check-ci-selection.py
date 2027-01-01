"""Require an exact, individually passing pytest inventory from the repo root."""

import hashlib
import inspect
import json
import os
import re
import subprocess
import sys
import tomllib
from collections import Counter
from contextlib import nullcontext
from functools import wraps
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile

import pytest
from iniconfig import IniConfig


INVENTORY = Path("tests/v4/fixtures/ci_required_cases.json")
GROUPS = {"foundation", "migration", "isolated", "strategy", "commands"}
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


def load_cases(group):
    require_file(INVENTORY)
    inventory = json.loads(
        INVENTORY.read_text(encoding="utf-8"), object_pairs_hook=unique_object
    )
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
            if len(set(names)) != len(names):
                raise ValueError("duplicate case")

    suites = inventory[group]
    for path in suites:
        require_file(Path(path))
    return suites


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
    def __init__(self):
        super().__init__()
        self.finished = False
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
        if plugin is self:
            return
        module = plugin.__name__ if inspect.ismodule(plugin) else type(plugin).__module__
        if not module.startswith("_pytest.") and (
            manager.get_hookcallers(plugin) or getattr(plugin, "pytest_plugins", ())
        ):
            self.invalid = True

    def pytest_keyboard_interrupt(self, excinfo):
        # pytest.exit can request status zero, even after the last item.
        self.invalid = True

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_sessionfinish(self, session, exitstatus):
        result = yield
        self.finished = exitstatus == pytest.ExitCode.OK
        return result

    def pytest_collection_finish(self, session):
        options = session.config.option
        if (
            options.collectonly or options.keyword or options.markexpr
            or options.deselect or options.runxfail
        ):
            self.invalid = True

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


def run_pytest(suites, base, audit):
    args = [
        "-q", "-ra", "-p", "no:cacheprovider", "--rootdir=.",
        "-o", "addopts=", "--strict-markers",
    ]
    # Pytest clears its basetemp. Give it a disposable child, never the CI root.
    with TemporaryDirectory(dir=base) if base else nullcontext() as tmp:
        if tmp:
            args.append(f"--basetemp={tmp}/pytest")
        return pytest.main([*args, *suites], plugins=[audit])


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


def isolated_child():
    _, _, path, base, descriptor = sys.argv
    fd = int(descriptor)
    blocked = set()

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
    error = guard_postgres(block)
    if error:
        return error
    audit = ExecutionAudit()
    status = run_pytest([path], base or None, audit)
    if blocked:
        return "CI selection: blocked " + ", ".join(sorted(blocked))
    if status or not audit.complete():
        return 1
    os.write(fd, evidence(audit.passed.elements()))
    return 0


def run_isolated(suites, base):
    # Internal bootstrap only: the checker CLI never accepts a path or subset.
    bootstrap = "import runpy, sys; sys.exit(runpy.run_path(sys.argv[1])['isolated_child']())"
    for path, names in suites.items():
        expected = evidence(f"{path}::{name}" for name in names)
        try:
            # A new private descriptor per child keeps pytest output separate.
            # An exit code of zero alone (including os._exit(0)) proves nothing.
            with TemporaryFile(dir=base) as record:
                fd = record.fileno()
                result = subprocess.run(
                    [sys.executable, "-B", "-c", bootstrap, __file__, path, str(base or ""), str(fd)],
                    pass_fds=(fd,), stdin=subprocess.DEVNULL, timeout=CHILD_TIMEOUT,
                )
                record.seek(0)
                if result.returncode or record.read(len(expected) + 1) != expected:
                    return f"CI selection: isolated execution failed for {path}"
        except subprocess.TimeoutExpired:
            return f"CI selection: isolated execution timed out for {path}"
        except OSError:
            return f"CI selection: isolated child error for {path}"
    return 0


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in GROUPS:
        return "CI selection: usage: check-ci-selection.py " + "|".join(sorted(GROUPS))
    try:
        suites = load_cases(sys.argv[1])
    except (OSError, ValueError, RuntimeError):
        return "CI selection: invalid inventory or missing suite"
    # Migration fixtures can regenerate a missing or truncated CSV. Reject
    # drift before any collection hook or fixture can repair the evidence.
    if sys.argv[1] == "migration":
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

    if sys.argv[1] in {"isolated", "strategy"}:
        return run_isolated(suites, base)

    expected = Counter(f"{path}::{name}" for path, names in suites.items() for name in names)
    audit = ExecutionAudit()
    status = run_pytest(suites, base, audit)
    if status or not audit.complete() or audit.collected != expected:
        return "CI selection: required cases did not each collect and pass exactly once"
    return 0


if __name__ == "__main__":
    sys.exit(main())
