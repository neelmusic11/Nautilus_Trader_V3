"""Exercise the CI gate in disposable repositories with real pytest sessions."""

import json
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


CHECKER = Path("scripts/v4/check-ci-selection.py")
INVENTORY = Path("tests/v4/fixtures/ci_required_cases.json")
FIRST = "tests/test_first.py"
SECOND = "tests/v4/test_second.py"
OTHER = "tests/migration/test_other.py"
LEFT = "tests/left/test_shared.py"
RIGHT = "tests/right/test_shared.py"
PASS = "def test_ok(): pass\n"


def fake_postgres_drivers(repo):
    # Shadow both packages in every child, even on hosts with native drivers.
    inert = (
        "from pathlib import Path\n"
        "def connect(*args, **kwargs):\n"
        "    Path('reached-driver').touch()\n"
        "    raise PermissionError('inert driver')\n"
    )
    v2 = repo / "psycopg2"
    v2.mkdir()
    (v2 / "__init__.py").write_text(
        "from . import extensions\nfrom ._psycopg import _connect\nconnect = _connect\n"
    )
    (v2 / "extensions.py").write_text("from ._psycopg import connection\n")
    (v2 / "_psycopg.py").write_text(
        inert + "_connect = connect\nclass connection:\n    __init__ = connect\n"
    )
    (repo / "psycopg.py").write_text(
        inert
        + "class Connection:\n"
        "    connect = classmethod(connect)\n"
        "class AsyncConnection:\n"
        "    @classmethod\n"
        "    async def connect(cls, *args, **kwargs): connect()\n"
    )


@pytest.fixture
def repo(tmp_path):
    fake_postgres_drivers(tmp_path)
    inventory = {
        "foundation": {FIRST: ["test_ok"], SECOND: ["test_case"]},
        "migration": {OTHER: ["test_other"]},
        "commands": {FIRST: ["test_ok"]},
        "strategy": {SECOND: ["test_case"]},
        "isolated": {LEFT: ["test_ok"], RIGHT: ["test_ok"]},
    }
    for path in (LEFT, RIGHT):
        (tmp_path / path).parent.mkdir(parents=True)
        (tmp_path / path).write_text(PASS)
    for path in (CHECKER, INVENTORY, Path(OTHER)):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / FIRST).write_text(PASS)
    (tmp_path / SECOND).write_text("def test_case(): pass\n")
    (tmp_path / OTHER).write_text("def test_other(): pass\n")
    (tmp_path / INVENTORY).write_text(json.dumps(inventory))
    (tmp_path / "pytest.ini").write_text("[pytest]\naddopts = --strict-markers\n")
    return tmp_path


def run(repo, *args, addopts="", success=False):
    shutil.copyfile(Path(__file__).resolve().parents[2] / CHECKER, repo / CHECKER)
    result = subprocess.run(
        [sys.executable, "-B", str(CHECKER), *(args or ("foundation",))],
        cwd=repo,
        env={"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTEST_ADDOPTS": addopts},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=30,
    )
    if success:
        assert result.returncode == 0, result.stdout
    else:
        assert result.returncode > 0, result.stdout
        assert "CI selection:" in result.stdout, result.stdout
    return result.stdout


def test_exact_parameter_ids_and_safe_ci_basetemp(repo):
    base = repo / "private"
    base.mkdir(mode=0o700)
    (base / "keep").touch()
    (repo / OTHER).write_text("raise AssertionError('wrong group')\n")
    (repo / FIRST).write_text(
        "import pytest\n"
        "@pytest.mark.parametrize('x', [1, 2], ids=['a', 'b-c'])\n"
        "def test_ok(x, tmp_path): assert 'private' in tmp_path.parts\n"
    )
    inventory = json.loads((repo / INVENTORY).read_text())
    inventory["foundation"][FIRST] = ["test_ok[b-c]", "test_ok[a]"]
    (repo / INVENTORY).write_text(json.dumps(inventory))
    output = run(repo, addopts=f"--basetemp={base} -p no:cacheprovider", success=True)
    assert "3 passed" in output
    assert (base / "keep").exists()
    assert not (repo / ".pytest_cache").exists()


CATALOG = Path("tests/migration/data")


def copy_catalog(repo):
    (repo / CATALOG).mkdir()
    for name in ("BTCUSDT-PERP_5m.csv", "ETHUSDT-PERP_5m.csv"):
        shutil.copyfile(Path(__file__).resolve().parents[2] / CATALOG / name, repo / CATALOG / name)


@pytest.mark.parametrize("symbol", ["BTCUSDT", "ETHUSDT"])
@pytest.mark.parametrize("damage", ["missing", "truncated", "modified", "symlink"])
def test_catalog_checked_before_migration_collection(repo, symbol, damage):
    copy_catalog(repo)
    path = repo / CATALOG / f"{symbol}-PERP_5m.csv"
    if damage == "missing":
        path.unlink()
    elif damage == "truncated":
        path.write_bytes(b"")
    elif damage == "modified":
        path.write_bytes(path.read_bytes() + b"\n")
    else:
        path.rename(repo / "other")
        path.symlink_to(repo / "other")
    (repo / "conftest.py").write_text("from pathlib import Path\nPath('collected').touch()\n")
    assert "catalog" in run(repo, "migration")
    assert not (repo / "collected").exists()


def test_migration_runs_only_its_explicit_files(repo):
    copy_catalog(repo)
    (repo / "pytest.ini").unlink()
    (repo / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\naddopts = "--strict-markers"\n'
    )
    (repo / FIRST).write_text("raise AssertionError('wrong group')\n")
    assert "1 passed" in run(repo, "migration", success=True)


def test_commands_require_exact_scope_and_passes(repo):
    (repo / SECOND).write_text("raise AssertionError('wrong group')\n")
    assert "1 passed" in run(repo, "commands", success=True)
    (repo / FIRST).write_text(PASS + "def test_extra(): pass\n")
    assert "required cases" in run(repo, "commands")
    (repo / FIRST).write_text("import pytest\ndef test_ok(): pytest.skip()\n")
    assert "required cases" in run(repo, "commands")


def test_strategy_uses_guarded_child_and_exact_evidence(repo):
    (repo / FIRST).write_text("raise AssertionError('wrong group')\n")
    assert "1 passed" in run(repo, "strategy", success=True)
    (repo / SECOND).write_text("def test_other(): pass\n")
    assert "isolated execution failed" in run(repo, "strategy")
    (repo / SECOND).write_text(
        "import sys\n"
        "def test_case():\n"
        "    try: sys.audit('socket.bind')\n"
        "    except PermissionError: pass\n"
    )
    assert "isolated execution failed" in run(repo, "strategy")


@pytest.mark.parametrize("group", ["foundation", "migration", "commands"])
@pytest.mark.parametrize("hook", [
    "def pytest_pyfunc_call(pyfuncitem): return True",
    "def pytest_runtest_setup(item): item.obj = lambda: None",
    "def pytest_configure(config): config.option.keyword = 'test'",
])
def test_require_actual_body_without_filters(repo, group, hook):
    if group == "migration":
        copy_catalog(repo)
    (repo / "conftest.py").write_text(hook + "\n")
    output = run(repo, group)
    assert "passed" in output and "required cases" in output


@pytest.mark.parametrize("group", ["commands", "isolated"])
@pytest.mark.parametrize("fault", ["async_body", "setup", "teardown"])
def test_reports_cannot_mask_unexecuted_body_or_phase_exception(repo, group, fault):
    if fault == "async_body":
        target = FIRST if group == "commands" else LEFT
        (repo / target).write_text("async def test_ok(): raise AssertionError('not awaited')\n")
        hook = (
            "def pytest_pyfunc_call(pyfuncitem):\n"
            "    result = pyfuncitem.obj()\n"
            "    if result is not None: result.close()\n"
            "    return True\n"
        )
    else:
        hook = (
            "import pytest\n"
            f"def pytest_runtest_{fault}(item): raise RuntimeError('phase failed')\n"
            "@pytest.hookimpl(wrapper=True)\n"
            "def pytest_runtest_makereport(item, call):\n"
            "    report = yield\n"
            f"    if call.when == {fault!r}: report.outcome = 'passed'\n"
            "    return report\n"
        )
    (repo / "conftest.py").write_text(hook)
    run(repo, group)


@pytest.mark.parametrize("group", ["commands", "isolated"])
@pytest.mark.parametrize("change", ["retry", "swallow", "exit", "finish"])
def test_exactly_once_requires_clean_execution(repo, group, change):
    hook = "import pytest\n"
    if change == "retry":
        for target in (FIRST, LEFT, RIGHT):
            (repo / target).write_text(
                "attempts = 0\n"
                "def test_ok():\n"
                "    global attempts\n"
                "    attempts += 1\n"
                "    assert attempts > 1\n"
            )
        hook += (
            "def pytest_pyfunc_call(pyfuncitem):\n"
            "    try: pyfuncitem.obj()\n"
            "    except AssertionError: pyfuncitem.obj()\n"
            "    return True\n"
        )
    elif change == "swallow":
        hook += (
            "@pytest.fixture(autouse=True)\n"
            "def broken():\n"
            "    yield\n"
            "    raise RuntimeError('bad teardown')\n"
            "@pytest.hookimpl(wrapper=True)\n"
            "def pytest_runtest_teardown(item):\n"
            "    try: return (yield)\n"
            "    except RuntimeError: return None\n"
        )
    else:
        name = "runtest_logfinish" if change == "exit" else "sessionfinish"
        hook += f"def pytest_{name}(): pytest.exit('incomplete', returncode=0)\n"
    (repo / "conftest.py").write_text(hook)
    run(repo, group)


@pytest.mark.parametrize("group", ["commands", "isolated"])
def test_declared_plugin_cannot_conceal_failed_teardown(repo, group):
    for target in (FIRST, LEFT, RIGHT):
        source = repo / target
        source.write_text('pytest_plugins = ["local_hooks"]\n' + PASS)
        source.with_name("local_hooks.py").write_text(
            "import pytest\n"
            "@pytest.fixture(autouse=True)\n"
            "def broken():\n"
            "    yield\n"
            "    raise RuntimeError('bad teardown')\n"
            "@pytest.hookimpl(wrapper=True)\n"
            "def pytest_runtest_teardown(item):\n"
            "    try: return (yield)\n"
            "    except RuntimeError: return None\n"
        )
    assert "1 passed" in run(repo, group)


@pytest.mark.parametrize("group", ["commands", "isolated"])
def test_fixture_plugin_cannot_hide_failed_teardown(repo, group):
    (repo / "conftest.py").write_text(
        "import pytest\n"
        "class Wrapper:\n"
        "    @pytest.hookimpl(wrapper=True)\n"
        "    def pytest_runtest_teardown(self, item):\n"
        "        try: return (yield)\n"
        "        except RuntimeError: return None\n"
        "@pytest.fixture(autouse=True)\n"
        "def setup(pytestconfig):\n"
        "    pytestconfig.pluginmanager.register(Wrapper())\n"
        "    yield\n"
        "    raise RuntimeError('teardown error')\n"
    )
    assert "1 passed" in run(repo, group)


def test_missing_suite(repo):
    (repo / SECOND).unlink()
    assert "missing" in run(repo)


def test_collection_only_cannot_substitute_for_executed_cases(repo):
    (repo / "conftest.py").write_text(
        "def pytest_configure(config): config.option.collectonly = True\n"
    )
    assert "2 tests collected" in run(repo)


@pytest.mark.parametrize(
    ("body", "evidence"),
    [
        ("# deliberately empty", "1 passed"),
        ("def test_renamed(): pass", "2 passed"),
        ("def test_case(): pass\ndef test_extra(): pass", "3 passed"),
        ("def test_case(): pytest.skip('unexpected')", "1 skipped"),
        ("@pytest.mark.xfail\ndef test_case(): assert False", "1 xfailed"),
        ("@pytest.mark.xfail\ndef test_case(): pass", "1 xpassed"),
        ("raise RuntimeError('collection broken')", "collection broken"),
        ("def test_case(): assert False", "1 failed"),
    ],
    ids=["zero", "renamed", "extra", "skip", "xfail", "xpass", "collection-error", "failure"],
)
def test_rejects_suite_drift_even_with_a_passing_sibling(repo, body, evidence):
    (repo / SECOND).write_text(f"import pytest\n{body}\n")
    assert evidence in run(repo)


@pytest.mark.parametrize(
    ("hook", "evidence"),
    [
        ("def pytest_collection_modifyitems(items): items.append(items[0])", "3 passed"),
        (
            "def pytest_collection_modifyitems(config, items):\n"
            "    config.hook.pytest_deselected(items=[items.pop()])",
            "1 deselected",
        ),
        (
            "def pytest_runtest_protocol(item, nextitem):\n"
            "    if item.name == 'test_case': return True",
            "1 passed",
        ),
        (
            "import pytest\n"
            "def pytest_runtest_teardown(item): pytest.skip('late skip')",
            "2 skipped",
        ),
    ],
    ids=["duplicate", "deselected-extra", "missing-call", "teardown-skip"],
)
def test_rejects_incomplete_or_duplicate_run(repo, hook, evidence):
    if "pytest_deselected" in hook:
        (repo / SECOND).write_text("def test_case(): pass\ndef test_extra(): pass\n")
    (repo / "conftest.py").write_text(hook + "\n")
    assert evidence in run(repo)


@pytest.mark.parametrize(
    "foundation",
    [
        {},
        {FIRST: []},
        {FIRST: "test_ok"},
        {FIRST: [1]},
        {FIRST: ["test_ok", "test_ok"]},
        {"tests/../tests/test_first.py": ["test_ok"]},
        {"--collect-only": ["test_ok"]},
        {FIRST + "::test_ok": ["test_ok"]},
    ],
)
def test_invalid_inventory(repo, foundation):
    inventory = json.loads((repo / INVENTORY).read_text())
    inventory["foundation"] = foundation
    (repo / INVENTORY).write_text(json.dumps(inventory))
    assert "inventory" in run(repo)


def test_duplicate_json_keys_cannot_hide_missing_file(repo):
    text = (repo / INVENTORY).read_text()
    (repo / INVENTORY).write_text('{"foundation": {}, ' + text[1:])
    assert "inventory" in run(repo)


@pytest.mark.parametrize("path", [SECOND, INVENTORY])
def test_redirected_inputs_are_rejected(repo, path):
    (repo / path).rename(repo / "outside")
    (repo / path).symlink_to(repo / "outside")
    assert "inventory" in run(repo)


@pytest.mark.parametrize(
    "args", [("unknown",), ("foundation", "--collect-only"), ("isolated", LEFT), (LEFT,)]
)
def test_only_group_argument_is_accepted(repo, args):
    assert "usage" in run(repo, *args)


@pytest.mark.parametrize(
    "addopts", ["--collect-only", "-k test_ok", "--runxfail", "--basetemp=.", "-p sentinel"]
)
def test_unsafe_pytest_addopts_are_rejected_without_echoing(repo, addopts):
    output = run(repo, addopts=addopts)
    assert "PYTEST_ADDOPTS" in output
    assert "sentinel" not in output


@pytest.mark.parametrize("addopts", ["--collect-only", "--runxfail", "-k test_ok"])
def test_config_cannot_silently_change_execution(repo, addopts):
    (repo / "pytest.ini").write_text(f"[pytest]\naddopts = {addopts}\n")
    assert "addopts" in run(repo)


def test_pyproject_cannot_inject_options(repo):
    (repo / "pytest.ini").unlink()
    (repo / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\naddopts = "-p sentinel"\n'
    )
    output = run(repo)
    assert "addopts" in output
    assert "sentinel" not in output


@pytest.mark.parametrize("group", [None, {}, {LEFT: ["test_ok", "test_ok"]}])
def test_isolated_is_mandatory_even_for_foundation(repo, group):
    inventory = json.loads((repo / INVENTORY).read_text())
    if group is None:
        del inventory["isolated"]
    else:
        inventory["isolated"] = group
    (repo / INVENTORY).write_text(json.dumps(inventory))
    assert "inventory" in run(repo)


def test_isolated_distinct_process_per_file_and_exact_ids(repo):
    base = repo / "private"
    base.mkdir(mode=0o700)
    (base / "keep").touch()
    (repo / FIRST).write_text("raise AssertionError('wrong group')\n")
    inventory = json.loads((repo / INVENTORY).read_text())
    for path in (LEFT, RIGHT):
        inventory["isolated"][path] = ["test_ok[b]", "test_ok[a]"]
        (repo / path).write_text(
            "import os, pytest\n"
            "from pathlib import Path\n"
            "@pytest.mark.parametrize('x', ['a', 'b'])\n"
            "def test_ok(x, tmp_path):\n"
            "    assert 'private' in tmp_path.parts\n"
            "    Path(__file__).with_suffix('.' + x).write_text(str(os.getpid()))\n"
        )
    (repo / INVENTORY).write_text(json.dumps(inventory))
    output = run(repo, "isolated", addopts=f"--basetemp={base} -p no:cacheprovider", success=True)
    assert output.count("2 passed") == 2
    pids = []
    for path in (LEFT, RIGHT):
        pid = (repo / path).with_suffix(".a").read_text()
        assert (repo / path).with_suffix(".b").read_text() == pid
        pids.append(pid)
    assert pids[0] != pids[1]
    assert list(base.iterdir()) == [base / "keep"]
    assert not (repo / ".pytest_cache").exists()


def test_isolated_missing_file_rejected_before_any_collection(repo):
    (repo / LEFT).write_text("from pathlib import Path\nPath('collected').touch()\n")
    (repo / RIGHT).unlink()
    assert "missing" in run(repo, "isolated")
    assert not (repo / "collected").exists()


def test_isolated_timeout_is_a_selection_failure(repo, monkeypatch):
    shutil.copyfile(Path(__file__).resolve().parents[2] / CHECKER, repo / CHECKER)
    (repo / LEFT).write_text("import time\ndef test_ok(): time.sleep(2)\n")
    monkeypatch.chdir(repo)
    monkeypatch.setenv("PYTEST_ADDOPTS", "")
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setattr(sys, "argv", [str(CHECKER), "isolated"])
    main = runpy.run_path(str(CHECKER))["main"]
    monkeypatch.setitem(main.__globals__, "CHILD_TIMEOUT", 0.2)
    assert "timed out" in main()


@pytest.mark.parametrize(
    ("body", "evidence"),
    [
        ("# empty", "no tests ran"),
        ("def test_renamed(): pass", "1 passed"),
        ("def test_ok(): pass\ndef test_extra(): pass", "2 passed"),
        ("def test_ok(): pytest.skip('unexpected')", "1 skipped"),
        ("@pytest.mark.xfail\ndef test_ok(): assert False", "1 xfailed"),
        ("@pytest.mark.xfail\ndef test_ok(): pass", "1 xpassed"),
        ("raise RuntimeError('collection broken')", "collection broken"),
        ("def test_ok(): assert False", "1 failed"),
        ("def test_ok(): os._exit(0)", "CI selection:"),
        ("def test_ok(): os._exit(7)", "CI selection:"),
    ],
)
def test_isolated_rejects_bad_second_child(repo, body, evidence):
    (repo / RIGHT).write_text(f"import os, pytest\n{body}\n")
    output = run(repo, "isolated")
    assert "1 passed" in output  # The first child's success cannot satisfy the second.
    assert RIGHT in output and evidence in output


@pytest.mark.parametrize(
    ("hook", "evidence"),
    [
        ("def pytest_collection_modifyitems(items): items.append(items[0])", "2 passed"),
        ("def pytest_configure(config): config.option.collectonly = True", "collected"),
        ("def pytest_configure(config): config.option.keyword = 'ok'", "1 passed"),
        ("def pytest_runtest_protocol(item, nextitem): return True", "no tests ran"),
        ("def pytest_pyfunc_call(pyfuncitem): return True", "1 passed"),
        ("def pytest_runtest_setup(item): item.runtest = lambda: None", "1 passed"),
        ("def pytest_runtest_setup(item): item.obj = lambda: None", "1 passed"),
        ("import pytest\ndef pytest_runtest_teardown(item): pytest.skip('late')", "1 skipped"),
    ],
)
def test_isolated_rejects_incomplete_or_filtered_execution(repo, hook, evidence):
    (repo / "conftest.py").write_text(hook + "\n")
    output = run(repo, "isolated")
    assert LEFT in output and evidence in output


@pytest.mark.parametrize("addopts", ["--collect-only", "-k test_ok", "--runxfail"])
def test_isolated_rejects_options_before_collection(repo, addopts):
    assert "PYTEST_ADDOPTS" in run(repo, "isolated", addopts=addopts)
    (repo / "pytest.ini").write_text(f"[pytest]\naddopts = {addopts}\n")
    assert "addopts" in run(repo, "isolated")


@pytest.mark.parametrize(
    "event",
    ["socket.connect", "socket.bind", "socket.getaddrinfo", "socket.sendto", "socket.sendmsg",
     "subprocess.Popen",
     "os.system", "sqlite3.connect"],
)
def test_isolated_rejects_caught_attempts_before_collection(repo, event):
    # Emit the exact CPython audit event without contacting any real resource.
    (repo / "conftest.py").write_text(
        "import sys\n"
        "try:\n"
        f"    sys.audit({event!r})\n"
        "except PermissionError:\n"
        "    pass\n"
        "else:\n"
        "    raise AssertionError('attempt not blocked')\n"
    )
    output = run(repo, "isolated")
    assert LEFT in output and "1 passed" in output and event in output


@pytest.mark.parametrize("callback", ["os._exit(7)", "sys.audit('socket.connect')"])
def test_isolated_child_must_finish_cleanly_after_passing(repo, callback):
    (repo / LEFT).write_text(
        "import atexit, os, sys\n"
        "@atexit.register\n"
        "def late():\n"
        "    sys.stdout.flush()\n"
        "    try:\n"
        f"        {callback}\n"
        "    except PermissionError:\n"
        "        pass\n"
        + PASS
    )
    output = run(repo, "isolated")
    assert LEFT in output and "1 passed" in output


@pytest.mark.parametrize(
    "attempt",
    [
        "psycopg2.connect()",
        "psycopg2.connect(async_=True)",
        "psycopg2._connect()",
        "psycopg2.extensions.connection()",
        "psycopg2._psycopg._connect()",
        "psycopg2._psycopg.connection()",
        "psycopg.connect()",
        "psycopg.Connection.connect()",
        "psycopg.AsyncConnection.connect()",
        "asyncio.run(psycopg.AsyncConnection.connect())",
    ],
)
def test_postgres_attempt_caught_in_conftest_still_invalidates_evidence(repo, attempt):
    (repo / "conftest.py").write_text(
        "import asyncio, psycopg, psycopg2\n"
        "from pathlib import Path\n"
        "assert Path(psycopg.__file__).resolve() == Path('psycopg.py').resolve()\n"
        "assert Path(psycopg2.__file__).resolve() == Path('psycopg2/__init__.py').resolve()\n"
        "try:\n"
        f"    {attempt}\n"
        "except PermissionError:\n"
        "    pass\n"
    )
    output = run(repo, "isolated")
    assert not (repo / "reached-driver").exists()
    assert "1 passed" in output and "blocked psycopg" in output and LEFT in output


@pytest.mark.parametrize("driver", ["psycopg2/__init__.py", "psycopg.py"])
@pytest.mark.parametrize("error", ["ModuleNotFoundError", "OSError"])
def test_postgres_installed_but_broken_fails_before_conftest(repo, driver, error):
    name = driver.split("/")[0].split(".")[0]
    (repo / driver).write_text(f"raise {error}('inert error')\n")
    (repo / "conftest.py").write_text("from pathlib import Path\nPath('collected').touch()\n")
    output = run(repo, "isolated")
    assert not (repo / "collected").exists()
    assert name in output and "inert error" not in output


def test_postgres_mocked_connections_are_allowed(repo):
    (repo / LEFT).write_text(
        "import asyncio, psycopg, psycopg2\n"
        "from unittest.mock import patch\n"
        "class Derived(psycopg2.extensions.connection): pass\n"
        "def test_ok():\n"
        "    with patch('psycopg2.connect', return_value='mock'):\n"
        "        assert psycopg2.connect() == 'mock'\n"
        "    with patch.object(psycopg.Connection, 'connect', return_value='mock'):\n"
        "        assert psycopg.Connection.connect() == 'mock'\n"
        "    with patch.object(psycopg.AsyncConnection, 'connect', return_value='mock'):\n"
        "        assert asyncio.run(psycopg.AsyncConnection.connect()) == 'mock'\n"
    )
    run(repo, "isolated", success=True)
    assert not (repo / "reached-driver").exists()


def test_postgres_drivers_optional_when_absent(monkeypatch):
    checker = runpy.run_path(str(CHECKER))
    # Hide installed packages without importing or touching either driver.
    with monkeypatch.context() as hidden:
        hidden.setattr(sys, "path", [])
        for name in ("psycopg2", "psycopg"):
            hidden.delitem(sys.modules, name, raising=False)
        assert checker["guard_postgres"](pytest.fail) is None
