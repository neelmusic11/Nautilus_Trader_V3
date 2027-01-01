"""Exercise the CI gate in disposable repositories with real pytest sessions."""

import hashlib
import json
import runpy
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryFile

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
    shutil.copyfile(Path(__file__).resolve().parents[2] / CHECKER, tmp_path / CHECKER)
    (tmp_path / FIRST).write_text(PASS)
    (tmp_path / SECOND).write_text("def test_case(): pass\n")
    (tmp_path / OTHER).write_text("def test_other(): pass\n")
    (tmp_path / INVENTORY).write_text(json.dumps(inventory))
    for name in (
        ".github/workflows/ci.yml", "runner/requirements-runtime.lock",
        "runner/requirements-ntcore-build.lock", "nui/manager/requirements.txt",
        "nautilus_core/pyproject.toml",
    ):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("# synthetic input\n")
    (tmp_path / "pytest.ini").write_text("[pytest]\naddopts = --strict-markers\n")
    return tmp_path


def run(repo, *args, addopts="", success=False, reports=None):
    env = {"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTEST_ADDOPTS": addopts}
    if reports is not None:
        env["NT_V4_REPORT_ROOT"] = str(reports)
    result = subprocess.run(
        [sys.executable, "-B", str(CHECKER), *(args or ("foundation",))],
        cwd=repo,
        env=env,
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


@pytest.fixture
def reports(tmp_path_factory):
    return tmp_path_factory.mktemp("reports")


def read_reports(root, group, number=1):
    stem = root / f"{group}-{number:03}"
    files = [stem.with_suffix(ext) for ext in (".json", ".txt", ".xml")]
    assert all(path.is_file() and path.stat().st_mode & 0o777 == 0o600 for path in files)
    data, text, xml = (path.read_text() for path in files)
    assert "SENSITIVE" not in data + text + xml
    summary = json.loads(data)
    assert summary["state"] in text
    return summary, text, ET.fromstring(xml)


@pytest.mark.parametrize("group", ["foundation", "commands", "migration", "isolated", "strategy"])
def test_reports_per_invocation(repo, reports, group):
    if group == "migration":
        copy_catalog(repo)
    run(repo, group, success=True, reports=reports)
    suites = json.loads((repo / INVENTORY).read_text())[group]
    batches = [{path: names} for path, names in suites.items()] if group == "isolated" else [suites]
    assert len(list(reports.iterdir())) == 3 * len(batches)
    for number, batch in enumerate(batches, 1):
        summary, text, xml = read_reports(reports, group, number)
        ids = [f"{path}::{name}" for path, names in batch.items() for name in names]
        assert summary["state"] == "passed"
        assert summary["collected"] == summary["passed"] == ids
        assert summary["deselected"] == summary["skipped"] == summary["failed"] == []
        assert [case.get("name") for case in xml.iter("testcase")] == ids
        assert all(node in text for node in ids)
    assert "report" in run(repo, group, reports=reports)


def test_reports_redact_unreviewed_ids_output_reasons_and_properties(repo, reports):
    (repo / FIRST).write_text(
        "import pytest\n"
        "def test_ok(record_property):\n"
        "    record_property('SENSITIVE_KEY', 'SENSITIVE_VALUE')\n"
        "    print('SENSITIVE_PRINT')\n"
        "    pytest.skip('SENSITIVE_SKIP')\n"
        "@pytest.mark.parametrize('x', [1, 2], ids=['SENSITIVE_A', 'SENSITIVE_B'])\n"
        "def test_extra(x): raise RuntimeError('SENSITIVE_ERROR')\n"
    )
    (repo / "conftest.py").write_text(
        "def pytest_collection_modifyitems(config, items):\n"
        "    config.hook.pytest_deselected(items=[items.pop()])\n"
    )
    assert "required cases" in run(repo, "commands", reports=reports)
    summary, text, xml = read_reports(reports, "commands")
    node = f"{FIRST}::test_ok"
    assert summary["state"] == "failed"
    assert summary["collected"] == [node, "<redacted>", "<redacted>"]
    assert summary["deselected"] == summary["failed"] == ["<redacted>"]
    assert summary["skipped"] == [{"nodeid": node, "reason": "call"}]
    assert "SKIPPED" in text and "FAILED" in text and "DESELECTED" in text
    assert xml.find(".//failure") is not None and xml.find(".//skipped") is not None
    assert xml.find(".//properties") is None


@pytest.mark.parametrize(("body", "state"), [
    ("def test_ok(): os._exit(0)", "incomplete"),
    ("def test_ok(): assert False, 'SENSITIVE_FAILURE'", "failed"),
    ("atexit.register(os._exit, 7)\n" + PASS, "failed"),
    ("atexit.register(sys.audit, 'socket.bind')\n" + PASS, "failed"),
])
def test_reports_child_failure_never_passes_or_credits_next_child(repo, reports, body, state):
    (repo / LEFT).write_text(f"import atexit, os, sys\n{body}\n")
    assert "isolated execution failed" in run(repo, "isolated", reports=reports)
    first, _, xml = read_reports(reports, "isolated")
    assert first["state"] == state
    assert first["collected"] == [f"{LEFT}::test_ok"]
    assert xml.find(".//failure") is not None or xml.find(".//error") is not None
    second, _, xml = read_reports(reports, "isolated", 2)
    assert second["state"] == "not_run" and second["passed"] == second["collected"] == []
    assert second["not_run"] == [f"{RIGHT}::test_ok"]
    assert xml.find(".//skipped") is not None


@pytest.mark.parametrize("kind", ["empty", "relative", "missing", "mode", "link", "repo", "base"])
def test_reports_reject_unsafe_root_before_collection(repo, reports, kind):
    (repo / "conftest.py").write_text("from pathlib import Path\nPath('collected').touch()\n")
    link = repo / "link"
    link.symlink_to(reports)
    inside = repo / "inside"
    inside.mkdir(mode=0o700)
    if kind == "mode":
        reports.chmod(0o750)
    root = {"empty": "", "relative": "inside", "missing": reports / "missing",
            "link": link, "repo": inside}.get(kind, reports)
    options = f"--basetemp={reports}" if kind == "base" else ""
    assert "report" in run(repo, reports=root, addopts=options)
    assert not (repo / "collected").exists() and not list(reports.iterdir())


@pytest.mark.parametrize("change", [
    "root.chmod(0o755)",
    "(root / 'late').touch()",
    "(root / 'commands-001.json').symlink_to(target)",
])
def test_reports_fail_closed_on_unsafe_write(repo, reports, change):
    target = repo / "keep"
    target.write_text("untouched")
    (repo / FIRST).write_text(
        "from pathlib import Path\n"
        f"root, target = Path({str(reports)!r}), Path({str(target)!r})\n"
        f"def test_ok(): {change}\n"
    )
    output = run(repo, "commands", reports=reports)
    assert "1 passed" in output and "report" in output
    assert target.read_text() == "untouched"
    assert not list(reports.glob("*.xml"))


@pytest.mark.parametrize("invalid", ["\x00", "\x0b", "\x1f", "\ud800", "\ufffe", "\uffff"])
def test_reports_reject_xml_invalid_ids_before_collection(repo, reports, invalid):
    inventory = json.loads((repo / INVENTORY).read_text())
    name = f"test_ok[SENSITIVE{invalid}]"
    inventory["commands"][FIRST] = [name]
    (repo / INVENTORY).write_text(json.dumps(inventory))
    # Give pytest the exact inventory ID without parameter escaping.
    (repo / FIRST).write_text(
        "from pathlib import Path\nPath('collected').touch()\n"
        f"globals()[{name!r}] = lambda: None\n"
    )
    output = run(repo, "commands", reports=reports)
    assert "invalid inventory" in output and "SENSITIVE" not in output
    assert not (repo / "collected").exists() and not list(reports.iterdir())


@pytest.mark.parametrize(("group", "path"), [("commands", FIRST), ("isolated", LEFT)])
@pytest.mark.parametrize("strict", [False, True])
def test_reports_reject_and_classify_xpass(repo, reports, group, path, strict):
    (repo / path).write_text(
        "import pytest\n"
        f"@pytest.mark.xfail(strict={strict}, reason='SENSITIVE_REASON')\n"
        "def test_ok(): print('SENSITIVE_OUTPUT')\n"
    )
    run(repo, group, reports=reports)
    summary, text, xml = read_reports(reports, group)
    node = f"{path}::test_ok"
    assert summary["state"] == "failed" and summary["xpass"] == [node]
    assert summary["passed"] == summary["failed"] == summary["skipped"] == summary["errors"] == []
    assert f"XPASS {node}" in text and "PASSED " not in text
    assert len(xml) == 1 and xml[0].get("name") == node
    assert xml.get("failures") == "1" and xml[0].find("failure").get("message") == "xpass"


def test_reports_preserve_reviewed_parameter_and_categorize_setup_skip(repo, reports):
    inventory = json.loads((repo / INVENTORY).read_text())
    inventory["strategy"][SECOND] = ["test_case[a&b]"]
    (repo / INVENTORY).write_text(json.dumps(inventory))
    (repo / SECOND).write_text(
        "import pytest\n"
        "@pytest.mark.skip(reason='SENSITIVE_SETUP')\n"
        "@pytest.mark.parametrize('x', [1], ids=['a&b'])\n"
        "def test_case(x): pass\n"
    )
    assert "isolated execution failed" in run(repo, "strategy", reports=reports)
    summary, text, xml = read_reports(reports, "strategy")
    node = f"{SECOND}::test_case[a&b]"
    assert summary["skipped"] == [{"nodeid": node, "reason": "setup"}]
    assert node in text and xml.find("testcase").get("name") == node


@pytest.mark.parametrize("hook", [
    "def pytest_pyfunc_call(pyfuncitem): return True",
    "def pytest_runtest_setup(item): item.obj = lambda: None",
    "def pytest_runtest_setup(item): item.runtest = lambda: None",
])
def test_reports_do_not_credit_bypassed_body(repo, reports, hook):
    (repo / "conftest.py").write_text(hook + "\n")
    (repo / FIRST).write_text("def test_ok(): raise AssertionError('SENSITIVE')\n")
    assert "1 passed" in run(repo, "commands", reports=reports)
    summary, text, xml = read_reports(reports, "commands")
    assert summary["passed"] == summary["not_run"] == []
    assert "PASSED " not in text
    assert len(xml) == 1 and xml.find("testcase/error") is not None


@pytest.mark.parametrize(("group", "path"), [("commands", FIRST), ("isolated", LEFT)])
@pytest.mark.parametrize("body", [
    "async def test_ok(): raise AssertionError('SENSITIVE')",
    "def test_ok(): return 'SENSITIVE'",
])
def test_reports_do_not_credit_non_none_returns(repo, reports, group, path, body):
    (repo / path).write_text(body + "\n")
    (repo / "conftest.py").write_text(
        "import inspect\n"
        "def pytest_pyfunc_call(pyfuncitem):\n"
        "    result = pyfuncitem.obj()\n"
        "    if inspect.iscoroutine(result): result.close()\n"
        "    return True\n"
    )
    assert "1 passed" in run(repo, group, reports=reports)
    summary, text, xml = read_reports(reports, group)
    node = f"{path}::test_ok"
    assert summary["state"] == "failed" and summary["passed"] == []
    assert summary["errors"] == [{"nodeid": node, "reason": "unverified"}]
    assert f"ERROR [unverified] {node}" in text and "PASSED " not in text
    assert len(xml) == 1 and xml[0].get("name") == node
    assert xml[0].find("error").get("message") == "unverified"


@pytest.mark.parametrize(("phase", "action", "tag"), [
    ("collection", "raise RuntimeError('SENSITIVE')", "error"),
    ("setup", "raise RuntimeError('SENSITIVE')", "error"),
    ("teardown", "raise RuntimeError('SENSITIVE')", "error"),
    ("teardown", "pytest.skip('SENSITIVE')", "skipped"),
    ("call", "assert False, 'SENSITIVE'", "failure"),
])
def test_reports_reconcile_one_outcome_per_execution(repo, reports, phase, action, tag):
    if phase == "collection":
        (repo / FIRST).write_text(action + "\n")
    elif phase == "call":
        (repo / FIRST).write_text(f"def test_ok(): {action}\n")
    else:
        (repo / "conftest.py").write_text(
            f"import pytest\ndef pytest_runtest_{phase}(item): {action}\n"
        )
    run(repo, "commands", reports=reports)
    summary, text, xml = read_reports(reports, "commands")
    node = f"{FIRST}::test_ok"
    assert summary["state"] == "failed" and summary["passed"] == []
    assert summary["failed"] == ([node] if tag == "failure" else [])
    if tag == "error":
        name = "<redacted>" if phase == "collection" else node
        assert summary["errors"] == [{"nodeid": name, "reason": phase}]
        assert f"ERROR [{phase}]" in text
    if tag == "skipped":
        assert summary["skipped"] == [{"nodeid": node, "reason": phase}]
    assert xml.get("errors") == str(int(tag == "error"))
    assert xml.get("failures") == str(int(tag == "failure"))
    assert len(xml.findall(f"testcase/{tag}")) == 1
    if phase != "collection":
        assert len(xml) == 1 and xml[0].get("name") == node


@pytest.mark.parametrize("phase", ["setup", "call", "teardown"])
@pytest.mark.parametrize("action", ["raise KeyboardInterrupt", "pytest.exit('SENSITIVE', returncode=1)"])
def test_reports_started_interruption_is_not_a_pending_case(repo, reports, phase, action):
    if phase == "call":
        (repo / FIRST).write_text(f"import pytest\ndef test_ok(): {action}\n")
    else:
        (repo / "conftest.py").write_text(
            f"import pytest\ndef pytest_runtest_{phase}(item): {action}\n"
        )
    assert "required cases" in run(repo, reports=reports)
    summary, text, xml = read_reports(reports, "foundation")
    node = f"{FIRST}::test_ok"
    assert summary["state"] == "incomplete" and summary["passed"] == []
    assert summary["not_run"] == [f"{SECOND}::test_case"]
    assert summary["interrupted"] == [node] and f"INTERRUPTED {node}" in text
    assert len(xml) == 2 and xml[0].find("error").get("message") == "interrupted"


@pytest.mark.parametrize("code", [None, 0, 1])
def test_reports_junit_shows_incomplete_invocation_after_skip(repo, reports, code):
    (repo / FIRST).write_text("import pytest\ndef test_ok(): pytest.skip('SENSITIVE')\n")
    (repo / "conftest.py").write_text(
        "import pytest\n"
        f"def pytest_runtest_logfinish(nodeid): pytest.exit('SENSITIVE', returncode={code!r})\n"
    )
    assert "required cases" in run(repo, reports=reports)
    summary, text, xml = read_reports(reports, "foundation")
    assert summary["state"] == "incomplete" and "foundation-001: incomplete" in text
    assert summary["skipped"] == [{"nodeid": f"{FIRST}::test_ok", "reason": "call"}]
    assert summary["not_run"] == [f"{SECOND}::test_case"]
    assert summary["interrupted"] == summary["passed"] == []
    assert xml.get("tests") == "3" and xml.get("skipped") == "2"
    assert xml.get("errors") == "1"
    assert xml.find("testcase[@name='invocation']/error").get("message") == "incomplete"


@pytest.mark.parametrize("code", [0, 1])
def test_session_finish_exit_is_incomplete(repo, reports, code):
    (repo / FIRST).write_text("import pytest\ndef test_ok(): pytest.skip('SENSITIVE')\n")
    (repo / "conftest.py").write_text(
        f"import pytest\ndef pytest_sessionfinish(): pytest.exit('SENSITIVE', returncode={code})\n"
    )
    run(repo, "commands", reports=reports)
    summary, text, xml = read_reports(reports, "commands")
    assert summary["state"] == "incomplete" and "commands-001: incomplete" in text
    assert xml.get("errors") == "1" and xml.get("skipped") == "1"
    assert xml.find("testcase[@name='invocation']/error").get("message") == "incomplete"


@pytest.mark.parametrize("group", ["commands", "isolated"])
def test_late_registration_voids_earlier_credit(repo, reports, group):
    (repo / "conftest.py").write_text(
        "import pytest\n"
        "class Late:\n"
        "    def pytest_runtest_logreport(self, report): pass\n"
        "@pytest.fixture(autouse=True)\n"
        "def setup(pytestconfig):\n"
        "    yield\n"
        "    pytestconfig.pluginmanager.register(Late())\n"
    )
    run(repo, group, reports=reports)
    summary, text, xml = read_reports(reports, group)
    assert not summary["passed"] and "PASSED " not in text
    assert xml.get("errors") == "1" and xml.find("testcase/error") is not None


@pytest.mark.parametrize("code", [0, 1])
def test_outer_finish_wrapper_cannot_certify_skip(repo, reports, code):
    (repo / FIRST).write_text("import pytest\ndef test_ok(): pytest.skip('SENSITIVE')\n")
    (repo / "conftest.py").write_text(
        "import pytest\n"
        "@pytest.hookimpl(wrapper=True, tryfirst=True)\n"
        "def pytest_sessionfinish():\n"
        "    yield\n"
        f"    pytest.exit('SENSITIVE', returncode={code})\n"
    )
    run(repo, "commands", reports=reports)
    summary, text, xml = read_reports(reports, "commands")
    assert summary["state"] == "incomplete" and "commands-001: incomplete" in text
    assert xml.get("errors") == "1" and xml.get("skipped") == "1"


@pytest.fixture
def event_context(repo, monkeypatch):
    # Receipt hashes must cover only the disposable inventory and checker.
    monkeypatch.chdir(repo)
    return {
        "event": "pull_request", "route": "ordinary", "job": "test",
        "run_id": "1234", "attempt": "2",
        "head": "a" * 40, "event_sha": "b" * 40,
        "runner_os": "Linux", "arch": "X64",
        "image_os": "ubuntu24", "image_version": "20261201.1.0",
    }


@pytest.mark.parametrize("damage", [
    "none", "identity", "missing", "extra", "link", "mode", "receipt", "unsafe-xml",
    "incomplete", "no-context", "foreign-id", "duplicate", "missing-root", "unreviewed",
])
def test_verify_reports_before_retention(repo, reports, event_context, monkeypatch, damage):
    shutil.copyfile(Path(__file__).resolve().parents[2] / CHECKER, repo / CHECKER)
    monkeypatch.chdir(repo)
    api = runpy.run_path(str(CHECKER))
    approved = hashlib.sha256(INVENTORY.read_bytes()).hexdigest()
    monkeypatch.setitem(api["main"].__globals__, "REVIEWED_INVENTORY", approved)
    if damage == "unreviewed":
        INVENTORY.write_text(INVENTORY.read_text().replace("test_ok", "test_ok[other]"))
    event_context["job"] = "accounting-contract"
    revision = " ".join(s * 40 for s in "bcda")
    context = api["receipt_context"](json.dumps(event_context), "isolated", revision)
    suites = api["load_cases"]("isolated")
    with api["diagnostics"](reports, "isolated", suites, None, context) as records:
        for record in records.values():
            if damage == "incomplete":
                continue
            record.start()
            record.log.seek(0, 2)
            record.log.write(
                b"collected 0\nstarted 0\nsetup_passed 0\nbody 0\ncall_passed 0\n"
                b"teardown_passed 0\nfinished -1\n"
            )
            record.state = "passed"
    target = reports / "isolated-001.json"
    if damage == "identity":
        event_context["attempt"] = "3"
    elif damage == "missing":
        target.unlink()
    elif damage == "extra":
        (reports / "unreviewed").touch()
    elif damage == "link":
        target.unlink()
        target.symlink_to(reports / "isolated-002.json")
    elif damage == "mode":
        target.chmod(0o644)
    elif damage == "receipt":
        (reports / "isolated-002.receipt.json").write_text("{}")
    elif damage in {"unsafe-xml", "foreign-id", "duplicate"}:
        if damage == "unsafe-xml":
            target = reports / "isolated-001.xml"
            target.write_text("SENSITIVE")
        else:
            data = json.loads(target.read_text())
            data["passed"] = ["SENSITIVE"] if damage == "foreign-id" else data["passed"] * 2
            target.write_text(json.dumps(data) + "\n")
        receipt = reports / "isolated-001.receipt.json"
        data = json.loads(receipt.read_text())
        data["files"][target.name] = hashlib.sha256(target.read_bytes()).hexdigest()
        receipt.write_text(json.dumps(data, sort_keys=True) + "\n")
    monkeypatch.setattr(sys, "argv", [str(CHECKER), "--verify-reports", "isolated"])
    # The outer CI pytest owns the parent of reports. Simulate the clean
    # verifier environment without consuming the caller's basetemp.
    monkeypatch.setenv("PYTEST_ADDOPTS", "")
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    main = api["main"]
    monkeypatch.setitem(main.__globals__, "checkout_revision", lambda: revision)
    monkeypatch.setitem(main.__globals__, "run_isolated", lambda *args: pytest.fail("reran tests"))
    monkeypatch.delenv("NT_V4_REPORT_ROOT", raising=False)
    monkeypatch.delenv("NT_V4_REPORT_CONTEXT", raising=False)
    if damage != "missing-root":
        monkeypatch.setenv("NT_V4_REPORT_ROOT", str(reports))
    if damage != "no-context":
        monkeypatch.setenv("NT_V4_REPORT_CONTEXT", json.dumps(event_context))
    status = main()
    assert bool(status) == (damage != "none")
    assert "SENSITIVE" not in str(status)


@pytest.mark.parametrize("event", ["push", "pull_request"])
def test_receipt_identifies_event_checkout_and_report_bytes(event_context, event, reports):
    api = runpy.run_path(str(CHECKER))
    event_context["event"] = event
    if event == "push":
        event_context["event_sha"] = event_context["head"]
    checkout = event_context["event_sha"]
    tree = "c" * 40
    parents = "d" * 40 + ((" " + event_context["head"]) if event != "push" else "")
    context = api["receipt_context"](
        json.dumps(event_context), "commands", f"{checkout} {tree} {parents}"
    )
    with api["diagnostics"](reports, "commands", {FIRST: ["test_ok"]}, None, context):
        pass
    data = json.loads((reports / "commands-001.receipt.json").read_text())
    assert event_context.items() <= data.items()
    assert data["checkout"] == checkout and data["tree"] == tree
    assert data["invocation"] == "commands-001"
    assert data["pytest"] == pytest.__version__
    assert data["inventory"] == hashlib.sha256(INVENTORY.read_bytes()).hexdigest()
    assert data["checker"] == hashlib.sha256(CHECKER.read_bytes()).hexdigest()
    assert data["inputs"] == {
        ".github/workflows/ci.yml": hashlib.sha256(Path(".github/workflows/ci.yml").read_bytes()).hexdigest(),
    }
    assert data["distributions"]["pytest"] == hashlib.sha256(pytest.__version__.encode()).hexdigest()
    assert "psycopg" not in data["distributions"]
    assert data["files"] == {
        name: hashlib.sha256((reports / name).read_bytes()).hexdigest()
        for name in ("commands-001.txt", "commands-001.xml", "commands-001.json")
    }


def test_dependency_receipt_redacts_metadata_and_missing_packages(monkeypatch, event_context):
    api = runpy.run_path(str(CHECKER))
    from importlib import metadata

    def lookup(name):
        if name == "psycopg":
            raise metadata.PackageNotFoundError(name)
        return "SENSITIVE"

    monkeypatch.setattr(metadata, "version", lookup)
    inputs, distributions = api["dependency_identity"]("accounting-contract")
    assert distributions["psycopg"] is None
    assert distributions["nautilus_trader"] == hashlib.sha256(b"SENSITIVE").hexdigest()
    assert "SENSITIVE" not in json.dumps(distributions)
    for path in ("runner/requirements-runtime.lock", "runner/requirements-ntcore-build.lock",
                 "nui/manager/requirements.txt", "nautilus_core/pyproject.toml"):
        assert inputs[path] == hashlib.sha256(Path(path).read_bytes()).hexdigest()
    monkeypatch.setattr(pytest, "__version__", "9.0.2+SENSITIVE")
    with pytest.raises(ValueError, match="version"):
        api["receipt_context"](
            json.dumps(event_context), "commands", " ".join(s * 40 for s in "bcda")
        )


@pytest.mark.parametrize(("field", "value"), [
    ("event", "workflow_dispatch"), ("event", "push"), ("route", "m2a"),
    ("job", "accounting-contract"), ("event_sha", "a" * 40),
    ("head", "d" * 40), ("attempt", "0"), ("attempt", True),
    ("run_id", "123.4"), ("arch", "unknown"), ("runner_os", "Darwin"),
    ("image_os", "ubuntu24\\n"), ("image_version", "SENSITIVE"),
    ("extra", "SENSITIVE"), ("image_os", None),
])
def test_receipt_rejects_unbound_identity(event_context, field, value):
    api = runpy.run_path(str(CHECKER))
    if value is None:
        del event_context[field]
    else:
        event_context[field] = value
    with pytest.raises(ValueError):
        api["receipt_context"](
            json.dumps(event_context), "commands", " ".join(s * 40 for s in "bcda")
        )


@pytest.mark.parametrize("fault", [
    "none", "missing-root", "no-git", "wrong-checkout", "bad-data", "shallow", "inventory",
])
def test_receipt_requires_root_and_git_before_execution(
    repo, reports, event_context, monkeypatch, fault
):
    shutil.copyfile(Path(__file__).resolve().parents[2] / CHECKER, repo / CHECKER)
    monkeypatch.chdir(repo)
    if fault != "missing-root":
        monkeypatch.setenv("NT_V4_REPORT_ROOT", str(reports))
    else:
        monkeypatch.delenv("NT_V4_REPORT_ROOT", raising=False)
    monkeypatch.setenv("PYTEST_ADDOPTS", "")
    monkeypatch.setattr(sys, "argv", [str(CHECKER), "commands"])
    raw = json.dumps(event_context) if fault != "bad-data" else "{"
    monkeypatch.setenv("NT_V4_REPORT_CONTEXT", raw)
    main = runpy.run_path(str(CHECKER))["main"]

    def git(*args, **kwargs):
        if fault == "no-git":
            raise subprocess.CalledProcessError(1, "git")
        head = ("a" if fault == "wrong-checkout" else "b") * 40
        if "rev-parse" in args[0]:
            return head.encode() + b"\n"
        if "cat-file" in args[0]:
            assert args[0][-1] == head
            return (
                b"tree " + b"c" * 40 + b"\nparent " + b"d" * 40 +
                b"\nparent " + b"a" * 40 + b"\nauthor SENSITIVE\n\nparent " + b"f" * 40
            )
        return " ".join([head] + [s * 40 for s in ("c" if fault == "shallow" else "cda")])

    called = []
    monkeypatch.setattr(subprocess, "check_output", git)
    if fault != "inventory":
        monkeypatch.setitem(
            main.__globals__, "REVIEWED_INVENTORY", hashlib.sha256(INVENTORY.read_bytes()).hexdigest()
        )
    monkeypatch.setitem(main.__globals__, "run_ordinary", lambda *args: called.append(True))
    status = main()
    if fault in ("none", "shallow"):
        assert not status and called == [True]
        receipt = json.loads((reports / "commands-001.receipt.json").read_text())
        assert receipt["parents"] == ["d" * 40, "a" * 40]
        assert "SENSITIVE" not in json.dumps(receipt)
        assert receipt["head"] == event_context["head"] and receipt["attempt"] == "2"
    else:
        assert status and not called and not list(reports.iterdir())


@pytest.mark.parametrize("damage", [
    "missing", "short", "wrong-attempt", "extra", "mode", "symlink", "alias",
])
def test_reports_recheck_all_outputs_before_return(reports, event_context, monkeypatch, damage):
    api = runpy.run_path(str(CHECKER))
    event_context["job"] = "accounting-contract"
    context = api["receipt_context"](
        json.dumps(event_context), "isolated", " ".join(s * 40 for s in "bcda")
    )
    render = api["Invocation"].render
    target = reports / "isolated-001.receipt.json"

    def render_next(self, name):
        if name == "isolated-002":
            if damage == "missing":
                target.unlink()
            elif damage == "short":
                target.write_bytes(b"")
            elif damage == "wrong-attempt":
                data = json.loads(target.read_text())
                data["attempt"] = "1"
                target.write_text(json.dumps(data, sort_keys=True) + "\n")
            elif damage == "extra":
                (reports / "unexpected").touch()
            elif damage == "mode":
                target.chmod(0o644)
            elif damage == "symlink":
                target.unlink()
                target.symlink_to(reports / "isolated-001.txt")
            else:
                (reports.parent / f"{reports.name}.alias").hardlink_to(target)
        return render(self, name)

    monkeypatch.setattr(api["Invocation"], "render", render_next)
    suites = {LEFT: ["test_ok"], RIGHT: ["test_ok"]}
    with pytest.raises((ValueError, OSError)):
        with api["diagnostics"](reports, "isolated", suites, None, context):
            pass


def test_reports_finalize_after_parent_interrupt(repo, reports, monkeypatch):
    shutil.copyfile(Path(__file__).resolve().parents[2] / CHECKER, repo / CHECKER)
    monkeypatch.chdir(repo)
    monkeypatch.setenv("NT_V4_REPORT_ROOT", str(reports))
    monkeypatch.setenv("PYTEST_ADDOPTS", "")
    monkeypatch.setattr(sys, "argv", [str(CHECKER), "isolated"])

    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(subprocess, "run", interrupt)
    with pytest.raises(KeyboardInterrupt):
        runpy.run_path(str(CHECKER))["main"]()
    assert read_reports(reports, "isolated")[0]["state"] == "incomplete"
    assert read_reports(reports, "isolated", 2)[0]["state"] == "not_run"


PASS_STREAM = (
    b"collected 0\nstarted 0\nsetup_passed 0\nbody 0\n"
    b"call_passed 0\nteardown_passed 0\nfinished -1\n"
)


@pytest.mark.parametrize("stream", [
    b"finished -1\n",
    b"collected 0\npassed 0\nfinished -1\n",
    *(PASS_STREAM.replace(line, b"") for line in PASS_STREAM.splitlines(keepends=True)),
    *(PASS_STREAM.replace(line, line * 2) for line in PASS_STREAM.splitlines(keepends=True)),
    PASS_STREAM.replace(b"body 0\ncall_passed 0", b"call_passed 0\nbody 0"),
    PASS_STREAM.replace(b"teardown_passed", b"teardown_skipped"),
    PASS_STREAM.replace(b"call_passed", b"call_failed"),
    PASS_STREAM.replace(b"started 0", b"started 9"),
    PASS_STREAM.replace(b" 0\n", b" -1\n"),
    PASS_STREAM.replace(b"finished -1", b"finished 0"),
    PASS_STREAM + b"collected 0\n",
    PASS_STREAM.rstrip(),
])
def test_reports_reject_invalid_passing_progress(stream):
    invocation = runpy.run_path(str(CHECKER))["Invocation"]
    with TemporaryFile() as log:
        report = invocation(log, {FIRST: ["test_ok"]})
        report.start()
        log.readline()
        log.write(stream)
        report.state = "passed"
        with pytest.raises(ValueError):
            report.render("commands-001")


def test_reports_reject_hook_masking_teardown_error(repo, reports):
    (repo / "conftest.py").write_text(
        "import pytest\n"
        "def pytest_runtest_teardown(item): raise RuntimeError('SENSITIVE')\n"
        "@pytest.hookimpl(wrapper=True)\n"
        "def pytest_runtest_makereport(item, call):\n"
        "    report = yield\n"
        "    if call.when == 'teardown': report.outcome = 'passed'\n"
        "    return report\n"
    )
    output = run(repo, "commands", reports=reports)
    assert "1 passed" in output and "required cases" in output
    summary, text, xml = read_reports(reports, "commands")
    node = f"{FIRST}::test_ok"
    assert summary["state"] == "failed"
    assert summary["passed"] == summary["failed"] == summary["skipped"] == []
    assert summary["errors"] == [{"nodeid": node, "reason": "teardown"}]
    assert f"ERROR [teardown] {node}" in text and "PASSED " not in text
    assert xml.get("errors") == "1" and xml.get("failures") == "0"
    assert len(xml) == 1 and xml[0].get("name") == node
    assert xml[0].find("error").get("message") == "teardown"


def test_exact_parameter_ids_and_safe_ci_basetemp(repo, reports):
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
    output = run(repo, addopts=f"--basetemp={base} -p no:cacheprovider", success=True, reports=reports)
    summary = json.loads((reports / "foundation-001.json").read_text())
    ordered = [f"{p}::{n}" for p, names in inventory["foundation"].items() for n in names]
    assert summary["passed"] == summary["collected"] == ordered
    assert "3 passed" in output
    assert (base / "keep").exists()
    assert not (repo / ".pytest_cache").exists()


CATALOG = Path("tests/migration/data")


def copy_catalog(repo):
    (repo / CATALOG).mkdir()
    # Bind only the disposable checker's digest pins to synthetic CSV bytes.
    checker = repo / CHECKER
    pins = runpy.run_path(str(checker))["CATALOG"]
    source = checker.read_text()
    for name in ("BTCUSDT-PERP_5m.csv", "ETHUSDT-PERP_5m.csv"):
        payload = f"fixture\n{name}\n".encode()
        (repo / CATALOG / name).write_bytes(payload)
        source = source.replace(pins[str(CATALOG / name)], hashlib.sha256(payload).hexdigest())
    checker.write_text(source)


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


@pytest.mark.parametrize("group", ["foundation", "commands", "migration"])
@pytest.mark.parametrize("diagnostics", [False, True])
@pytest.mark.parametrize("action", [
    "os._exit(0)",
    "pytest.exit('SENSITIVE', returncode=0)",
    "atexit.register(os._exit, 0)",
    "atexit.register(os._exit, 7)",
], ids=["hard-exit", "pytest-exit", "shutdown-zero", "shutdown-nonzero"])
def test_ordinary_requires_clean_child_completion(repo, reports, group, diagnostics, action):
    if group == "migration":
        copy_catalog(repo)
    suites = json.loads((repo / INVENTORY).read_text())[group]
    path = next(iter(suites))
    name, = suites[path]
    (repo / path).write_text(f"import atexit, os, pytest\ndef {name}(): {action}\n")
    output = run(repo, group, reports=reports if diagnostics else None)
    assert "required cases" in output
    if diagnostics:
        summary, text, xml = read_reports(reports, group)
        if action.startswith("atexit"):
            assert summary["state"] == "failed"
            assert xml.find("testcase[@name='invocation']/error") is not None
        else:
            assert summary["state"] == "incomplete" and not summary["passed"]
            assert summary["interrupted"] == [f"{path}::{name}"]
            assert summary["not_run"] == ([f"{SECOND}::test_case"] if group == "foundation" else [])
        assert xml.get("errors") == "1" and f"{group}-001: passed" not in text


@pytest.mark.parametrize("fault", ["missing", "wrong", "extra", "nonzero", "timeout", "spawn"])
def test_ordinary_progress_cannot_replace_parent_proof(repo, monkeypatch, fault):
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "argv", [str(CHECKER), "commands"])
    api = runpy.run_path(str(repo / CHECKER))
    suites = {FIRST: ["test_ok"]}
    launched = []

    def child(args, *, pass_fds, timeout, **kwargs):
        launched.append(args)
        assert timeout == api["CHILD_TIMEOUT"]
        if fault == "spawn":
            raise OSError
        record, progress = pass_fds
        assert record != progress
        with open(progress, "ab", closefd=False) as log:
            log.write(PASS_STREAM)
        proof = api["evidence"]([f"{FIRST}::test_ok"])
        with open(record, "wb", closefd=False) as output:
            output.write({"missing": b"", "wrong": b"[]", "extra": proof + b"!"}.get(fault, proof))
        if fault == "timeout":
            raise subprocess.TimeoutExpired(args, timeout)
        return subprocess.CompletedProcess(args, int(fault == "nonzero"))

    monkeypatch.setattr(subprocess, "run", child)
    with TemporaryFile() as log:
        report = api["Invocation"](log, suites)
        assert api["run_ordinary"](suites, None, report)
        assert len(launched) == 1
        assert report.summary()["state"] != "passed"


def test_ordinary_uses_one_unguarded_child_in_inventory_order(repo, reports):
    inventory = json.loads((repo / INVENTORY).read_text())
    inventory["foundation"] = {SECOND: ["test_case"], FIRST: ["test_ok"]}
    (repo / INVENTORY).write_text(json.dumps(inventory))
    (repo / SECOND).write_text(
        "import os, sys\nfrom pathlib import Path\n"
        "def test_case():\n"
        "    sys.audit('socket.bind')\n"
        "    assert os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] == '1'\n"
        "    assert 'NT_V4_REPORT_ROOT' not in os.environ and 'PYTEST_ADDOPTS' not in os.environ\n"
        "    Path('pid').write_text(str(os.getpid()))\n"
    )
    (repo / FIRST).write_text(
        "import os\nfrom pathlib import Path\n"
        "def test_ok(): assert Path('pid').read_text() == str(os.getpid())\n"
    )
    assert "2 passed" in run(repo, success=True, reports=reports)
    summary, _, _ = read_reports(reports, "foundation")
    assert summary["passed"] == [f"{SECOND}::test_case", f"{FIRST}::test_ok"]


@pytest.mark.parametrize(("group", "path", "name", "location"), [
    ("commands", FIRST, "test_ok", "script"),
    ("isolated", LEFT, "test_ok", "root"),
    ("strategy", SECOND, "test_case", "root"),
])
def test_child_preserves_import_location(repo, group, path, name, location):
    (repo / CHECKER.parent / "origin.py").write_text("location = 'script'\n")
    (repo / "origin.py").write_text("location = 'root'\n")
    (repo / path).write_text(
        f"import origin\ndef {name}(): assert origin.location == {location!r}\n"
    )
    run(repo, group, success=True)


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
def test_exactly_once_requires_clean_execution(repo, group, change, reports):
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
    run(repo, group, reports=reports)
    summary, text, xml = read_reports(reports, group)
    assert summary["state"] != "passed"
    assert not summary["passed"] and "PASSED " not in text
    assert xml.get("errors") != "0" and all(case.find("error") is not None for case in xml)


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


@pytest.mark.parametrize(("group", "path", "name"), [
    ("isolated", LEFT, "test_ok"), ("strategy", SECOND, "test_case"),
])
@pytest.mark.parametrize("diagnostics", [False, True])
@pytest.mark.parametrize("callback", ["os._exit(0)", "sys.audit('socket.bind')"])
def test_guarded_shutdown_cannot_certify_success(
    repo, reports, group, path, name, diagnostics, callback
):
    (repo / path).write_text(
        "import atexit, os, sys\n"
        "@atexit.register\n"
        "def late():\n"
        "    sys.stdout.flush()\n"
        "    try:\n"
        f"        {callback}\n"
        "    except PermissionError:\n"
        "        pass\n"
        f"def {name}(): pass\n"
    )
    output = run(repo, group, reports=reports if diagnostics else None)
    assert "1 passed" in output and f"isolated execution failed for {path}" in output
    if diagnostics:
        summary, _, xml = read_reports(reports, group)
        assert summary["state"] == "failed" and xml.get("errors") == "1"
        if group == "isolated":
            assert read_reports(reports, group, 2)[0]["state"] == "not_run"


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
