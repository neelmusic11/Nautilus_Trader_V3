"""Require an exact, individually passing pytest inventory from the repo root."""

import hashlib
import json
import os
import re
import sys
import tomllib
from collections import Counter
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from iniconfig import IniConfig


INVENTORY = Path("tests/v4/fixtures/ci_required_cases.json")
GROUPS = {"foundation", "migration"}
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


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in GROUPS:
        return "CI selection: usage: check-ci-selection.py foundation|migration"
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

    expected = Counter(f"{path}::{name}" for path, names in suites.items() for name in names)
    audit = Selection()
    args = [
        "-q", "-ra", "-p", "no:cacheprovider", "--rootdir=.",
        "-o", "addopts=", "--strict-markers",
    ]
    # Pytest clears its basetemp. Give it a disposable child, never the CI root.
    with TemporaryDirectory(dir=base) if base else nullcontext() as tmp:
        if tmp:
            args.append(f"--basetemp={tmp}/pytest")
        status = pytest.main([*args, *suites], plugins=[audit])
    if status or audit.invalid or audit.collected != expected or audit.passed != expected:
        return "CI selection: required cases did not each collect and pass exactly once"
    return 0


if __name__ == "__main__":
    sys.exit(main())
