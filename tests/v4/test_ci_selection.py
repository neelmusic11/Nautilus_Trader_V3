"""Exercise the CI gate in disposable repositories with real pytest sessions."""

import hashlib
import json
import runpy
import shutil
import subprocess
import sys
import sysconfig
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


# The earlier CI-only pin and the expected later build/runtime pin.
_ACCOUNTING_REPLACEMENTS = {
    "packaging": ("26.4", "26.3"),
    "certifi": ("2026.11.20", "2026.10.23"),
    "charset-normalizer": ("3.5.3", "3.5.2"),
    "cryptography": ("41.0.7", "50.0.2"),
    "msgspec": ("0.20.0", "0.22.0"),
    "pyarrow": ("23.0.1", "22.0.0"),
    "PyYAML": ("6.0.1", "6.0.3"),
    "requests": ("2.31.0", "2.34.2"),
}


def _accounting_metadata(monkeypatch):
    from importlib import metadata

    versions = {name: final for name, (_, final) in _ACCOUNTING_REPLACEMENTS.items()}
    original = metadata.version

    def lookup(name):
        if name not in versions:
            return original(name)
        if versions[name] is None:
            raise metadata.PackageNotFoundError(name)
        return versions[name]

    monkeypatch.setattr(metadata, "version", lookup)
    return versions


def test_accounting_replacement_versions_match_reviewed_lock_inputs():
    import re

    for name, (_, final) in _ACCOUNTING_REPLACEMENTS.items():
        lock = "ntcore-build" if name == "packaging" else "runtime"
        lines = Path(f"runner/requirements-{lock}.lock").read_text().splitlines()
        (row,) = [line for line in lines if line.lower().startswith(name.lower() + "==")]
        assert re.fullmatch(re.escape(name + "==" + final) + r"( --hash=sha256:[0-9a-f]{64})+", row)


@pytest.mark.parametrize("package", [
    "packaging", "certifi", "charset-normalizer", "cryptography", "msgspec", "pyarrow", "PyYAML", "requests",
])
@pytest.mark.parametrize("fault", ["missing", "earlier"])
def test_accounting_receipt_requires_final_versions(event_context, monkeypatch, package, fault):
    versions = _accounting_metadata(monkeypatch)
    api = runpy.run_path(str(CHECKER))
    event_context["job"] = "accounting-contract"
    revision = " ".join(c * 40 for c in "bcda")
    for group in ("migration", "strategy", "isolated"):
        context = api["receipt_context"](json.dumps(event_context), group, revision)
        assert context["distributions"][package] == hashlib.sha256(versions[package].encode()).hexdigest()
    versions[package] = None if fault == "missing" else _ACCOUNTING_REPLACEMENTS[package][0]
    for group in ("migration", "strategy", "isolated"):
        with pytest.raises(ValueError, match="^accounting dependency mismatch$"):
            api["receipt_context"](json.dumps(event_context), group, revision)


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
    _accounting_metadata(monkeypatch)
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


@pytest.mark.parametrize("case", [
    "fail-first", "fail-last", "interrupted", "collection", "skip", "deselected",
    "all-passed", "all-not-run", "later-pass", "attempt", "receipt", "xml", "extra",
    "symlink", "mode", "foreign", "dupe", "overlap", "bad-reason", "unexpected-key",
])
def test_failed_batch_is_diagnostic_only(repo, reports, event_context, monkeypatch, case, capsys):
    _accounting_metadata(monkeypatch)
    api = runpy.run_path(str(CHECKER))
    main = api["main"]
    revision = " ".join(c * 40 for c in "bcda")
    monkeypatch.setitem(main.__globals__, "checkout_revision", lambda: revision)
    monkeypatch.setitem(main.__globals__, "REVIEWED_INVENTORY", hashlib.sha256(INVENTORY.read_bytes()).hexdigest())
    monkeypatch.setitem(main.__globals__, "run_isolated", lambda *args: pytest.fail("ran tests"))
    monkeypatch.setenv("PYTEST_ADDOPTS", "")
    event_context["job"] = "accounting-contract"
    context = api["receipt_context"](json.dumps(event_context), "isolated", revision)
    suites = api["load_cases"]("isolated")
    start = b"collected 0\nstarted 0\nsetup_passed 0\nbody 0\n"
    end = b"teardown_passed 0\nfinished -1\n"
    good = start + b"call_passed 0\n" + end
    stream = {
        "interrupted": start,
        "collection": b"collection_failed -1\nfinished -1\n",
        "skip": start + b"call_skipped 0\n" + end,
        "deselected": b"collected 0\ndeselected 0\nfinished -1\n",
    }.get(case, start + b"call_failed 0\n" + end)
    with api["diagnostics"](reports, "isolated", suites, None, context) as records:
        for i, record in enumerate(records.values()):
            if case == "all-not-run" or (i == 1 and case not in ("fail-last", "all-passed", "later-pass")):
                continue
            passed = case == "all-passed" or (case == "fail-last" and not i) or (case == "later-pass" and i)
            record.start()
            record.log.seek(0, 2)
            record.log.write(good if passed else stream)
            if passed:
                record.state = "passed"

    name = "isolated-001"
    target = reports / (name + ".json")
    if case == "attempt":
        event_context["attempt"] = "4"
    elif case == "receipt":
        (reports / (name + ".receipt.json")).write_text("{}")
    elif case == "xml":
        (reports / (name + ".xml")).write_text("SENSITIVE")
    elif case == "extra":
        (reports / "other").touch()
    elif case == "symlink":
        target.unlink()
        target.symlink_to(reports / "isolated-002.json")
        os = api["os"]
        original = os.open

        def checked_open(path, *args, **kwargs):
            if path == target.name:
                pytest.fail("attempted to open a non-regular entry")
            return original(path, *args, **kwargs)

        monkeypatch.setattr(os, "open", checked_open)
    elif case == "mode":
        target.chmod(0o644)
    elif case in ("foreign", "dupe", "overlap", "bad-reason", "unexpected-key"):
        data = json.loads(target.read_bytes())
        node = data["failed"][0]
        if case == "foreign":
            data["failed"] = ["SENSITIVE"]
        elif case == "dupe":
            data["failed"].append(node)
        elif case == "overlap":
            data["passed"].append(node)
        elif case == "bad-reason":
            data["failed"] = []
            data["errors"] = [{"nodeid": node, "reason": "SENSITIVE"}]
        else:
            data["unreviewed"] = "SENSITIVE"
        # Recompute even the receipt. Self-consistent hashes must not suffice.
        parts = api["Invocation"].format_summary(name, data)
        parts["receipt.json"] = api["receipt"](name, parts, context)
        for ext, value in parts.items():
            (reports / f"{name}.{ext}").write_text(value)

    def verify(flag):
        monkeypatch.setattr(sys, "argv", [str(CHECKER), flag, "isolated"])
        monkeypatch.setenv("NT_V4_REPORT_ROOT", str(reports))
        monkeypatch.setenv("NT_V4_REPORT_CONTEXT", json.dumps(event_context))
        return main()

    result = verify("--inspect-failure")
    assert result and "SENSITIVE" not in str(result)
    assert (result == 3) == (case in {
        "fail-first", "fail-last", "interrupted", "collection", "skip", "deselected",
    })
    assert (verify("--verify-reports") == 0) == (case == "all-passed")
    output = capsys.readouterr()
    assert "SENSITIVE" not in output.out + output.err


def test_diagnostic_inspection_rejects_reordered_missing_cases(repo, reports, event_context):
    api = runpy.run_path(str(CHECKER))
    suites = api["load_cases"]("foundation")
    revision = " ".join(c * 40 for c in "bcda")
    context = api["receipt_context"](json.dumps(event_context), "foundation", revision)
    with api["diagnostics"](reports, "foundation", suites, None, context) as records:
        records[None].start()
    name = "foundation-001"
    data = json.loads((reports / f"{name}.json").read_bytes())
    assert len(data["not_run"]) == 2
    data["not_run"].reverse()
    parts = api["Invocation"].format_summary(name, data)
    parts["receipt.json"] = api["receipt"](name, parts, context)
    for ext, value in parts.items():
        (reports / f"{name}.{ext}").write_text(value)
    with pytest.raises(ValueError):
        api["verify_batch"](reports, "foundation", suites, None, context, failure=True)

@pytest.mark.parametrize("body", [
    "def test_ok(): assert False, 'SENSITIVE'",
    "def test_ok(): pytest.skip('SENSITIVE')",
    "def test_ok(): os._exit(0)",
])
def test_diagnostic_inspection_never_runs_a_child(repo, reports, event_context, monkeypatch, body):
    # Produce a real failing pytest command in a synthetic project.
    (repo / FIRST).write_text("import pytest, os\n" + body + "\n")
    api = runpy.run_path(str(CHECKER))
    main = api["main"]
    monkeypatch.setitem(main.__globals__, "checkout_revision", lambda: " ".join(c * 40 for c in "bcda"))
    monkeypatch.setitem(main.__globals__, "REVIEWED_INVENTORY", hashlib.sha256(INVENTORY.read_bytes()).hexdigest())
    monkeypatch.setenv("PYTEST_ADDOPTS", "")
    monkeypatch.delenv("PYTEST_PLUGINS", raising=False)

    def invoke(*flags):
        monkeypatch.setattr(sys, "argv", [str(CHECKER), *flags, "commands"])
        monkeypatch.setenv("NT_V4_REPORT_ROOT", str(reports))
        monkeypatch.setenv("NT_V4_REPORT_CONTEXT", json.dumps(event_context))
        return main()

    assert "required cases" in invoke()
    before = {p.name: p.read_bytes() for p in reports.iterdir()}
    assert len(before) == 4 and all(b"SENSITIVE" not in v for v in before.values())
    monkeypatch.setitem(main.__globals__, "run_ordinary", lambda *args: pytest.fail("unexpected run"))
    assert invoke("--inspect-failure") == 3
    assert invoke("--verify-reports")
    assert before == {p.name: p.read_bytes() for p in reports.iterdir()}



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
    _accounting_metadata(monkeypatch)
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


NATIVE_OBSERVER = Path("scripts/v4/pf2_native_receipts.py")


M2B_RECEIPTS = Path("scripts/v4/m2b_fixture_receipts.py")
M2B_JOB = "push 17 1 " + " ".join(x * 40 for x in "aaabc")
M2B_DIGEST = "bc27c562ad34e1c7ed481fe2a48cde16cd5b965b3332fac38bfed47ed3a019f3"


@pytest.mark.parametrize("fault", [
    "none", "missing", "extra", "skip", "xfail", "setup", "teardown",
    "fail", "exit", "filtered", "late", "context", "swapped",
])
def test_m2b_offline_receipt(repo, fault):
    # Inert stand-ins only. Keep every reviewed node ID but never import the
    # real provider or catalog suite in a dependency-light environment.
    observer = runpy.run_path(str(M2B_RECEIPTS))
    cases = observer["CASES"]
    ids = sorted(f"{p}::{name}" for p, names in cases.items() for name in names)
    assert len(ids) == len(set(ids)) == 49
    assert hashlib.sha256(json.dumps(ids).encode("ascii")).hexdigest() == M2B_DIGEST
    for script in (M2B_RECEIPTS, NATIVE_OBSERVER):
        shutil.copy(script, repo / script)
    shutil.copy(CHECKER, repo / CHECKER)
    for path, names in cases.items():
        dst = repo / path
        dst.parent.mkdir(parents=True, exist_ok=True)
        groups = {}
        for name in names:
            base, _, arg = name.partition("[")
            groups.setdefault(base, []).append(arg.removesuffix("]"))
        code = "import atexit, os, pytest\n"
        code += "assert 'NTV4_PF2_JOB' not in os.environ\n"
        if fault in ("extra", "swapped", "missing"):
            code += (
                "from pathlib import Path\n@pytest.fixture(autouse=True)\n"
                "def check_setup(): Path('entered-setup').touch()\n"
            )
        for name, params in groups.items():
            # Deliberately fail if an unreviewed family gets selected.
            focus = name == "test_acquisition_checks_each_returned_bar"
            body = "pass"
            if focus:
                if fault == "missing":
                    params.pop()
                if fault == "extra":
                    params.append("extra")
                if fault == "swapped":
                    params[-1] = "wrong"
                if fault in ("setup", "teardown"):
                    moment = "assert False\n    yield" if fault == "setup" else "yield\n    assert False"
                    code += f"@pytest.fixture(autouse=True)\ndef boundary():\n    {moment}\n"
                body = {
                    "skip": "pytest.skip()", "xfail": "pytest.xfail()",
                    "fail": "assert False", "exit": "pytest.exit('early', returncode=0)",
                    "late": "atexit.register(os._exit, 0)",
                }.get(fault, body)
                if fault in ("extra", "swapped", "missing"):
                    body = "Path('entered-' + value).touch()"
            if params == [""]:
                code += f"def {name}(): {body}\n"
            else:
                code += f"@pytest.mark.parametrize('value', {params!r})\ndef {name}(value): {body}\n"
        dst.write_text(code + "def test_unrelated(): assert False\n")
    job = M2B_JOB if fault != "context" else "push 17"
    env = {"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "NTV4_PF2_JOB": job}
    if fault == "filtered":
        env["PYTEST_ADDOPTS"] = "-k acquisition"
    run = subprocess.run(
        [sys.executable, "-B", str(M2B_RECEIPTS), "run"], cwd=repo, env=env,
        capture_output=True, timeout=30,
    )
    lines = [line for line in run.stdout.splitlines(keepends=True) if line.startswith(b"NTV4_M2B ")]
    if fault != "none":
        assert run.returncode != 0 and not lines, run
        assert not list(repo.glob("entered-*"))
        return
    assert run.returncode == 0 and len(lines) == 1, run
    line, = lines
    assert M2B_DIGEST.encode() in line
    for data, context in (
        (line, job), (line * 2, job), (line[:-1], job),
        (line.replace(M2B_DIGEST.encode(), b"0" * 64), job),
        (line, job.replace("17 1", "18 1")), (line, job.replace("17 1", "17 2")),
    ):
        checked = subprocess.run(
            [sys.executable, "-B", str(M2B_RECEIPTS), "verify"], input=data,
            cwd=repo, env={**env, "NTV4_PF2_JOB": context}, capture_output=True, timeout=15,
        )
        assert (checked.returncode == 0) == (data == line and context == job)


@pytest.mark.parametrize(("role", "fault"), [
    ("lightweight", "none"), ("native", "none"),
    ("native", "skipped"), ("lightweight", "unrelated-skip"),
    ("lightweight", "setup-skip"), ("lightweight", "wrong-import"),
    ("lightweight", "missing-host"), ("native", "missing"),
    ("native", "extra"), ("native", "replaced"), ("native", "non-none"),
    ("native", "filter"), ("native", "early"), ("native", "xfail"),
    ("native", "teardown"), ("native", "failed"), ("native", "wrong-source"),
    ("native", "repeat"), ("native", "wrong-parameter"),
    ("native", "masked-teardown"), ("native", "masked-setup"),
    ("native", "masked-error"), ("native", "masked-xfail"),
    ("native", "late-exit"), ("native", "masked-call"),
    ("lightweight", "broken-install"), ("native", "early-replaced"),
    ("native", "early-code"), ("lightweight", "blocked"),
    ("native", "swapped-value"), ("lightweight", "swapped-value"),
    ("native", "swapped-call"), ("native", "subclass"),
    ("native", "swapped-node"), ("lightweight", "swapped-node"),
    ("native", "swapped-report"), ("lightweight", "swapped-report"),
    *(("lightweight", "direct-" + case) for case in (
        "missing", "extra", "substitute", "skip", "xfail", "duplicate",
        "masked", "setup", "teardown", "bypass", "repeat", "filter", "no-finish",
        "late-remove", "silent-setup",
    )),
])
def test_pf2_observed_counterpart(tmp_path, role, fault):
    # Disposable pytest module. No actual host package or service imports.
    module = "tests/v4/test_pf2_native_host.py"
    case = "test_native_providers_load_only_bound_instruments"
    ids = ["a", "b"]
    if fault == "wrong-parameter":
        ids = ["a", "c"]
    elif fault == "missing":
        ids.pop()
    elif fault == "extra":
        ids.append("c")
    action = {
        "early-code": "assert False", "early-replaced": "assert False",
        "skipped": "pytest.skip('late')", "unrelated-skip": "pytest.skip('unrelated')",
        "wrong-import": "pytest.importorskip('wrong_package')",
        "early": "pytest.exit('early', returncode=0)", "non-none": "return 1",
        "xfail": "pytest.xfail('bad')", "failed": "assert False",
        "masked-error": "assert False", "masked-xfail": "pytest.xfail('hidden')",
    }.get(fault, "pytest.importorskip('nautilus_trader')" if role == "lightweight" else "pass")
    target = tmp_path / module
    target.parent.mkdir(parents=True)
    before = "@pytest.mark.skip\n" if fault == "setup-skip" else ""
    target.write_text(
        f"import pytest\n{before}@pytest.mark.parametrize('x', {ids!r})\n"
        f"def {case}(x): {action}\n"
        "def test_other(): " + ("pytest.skip()" if fault == "missing-host" else "pass") + "\n"
    )
    hooks = {
        "swapped-node": (
            # Override the public lookup in this disposable process. Pytest
            # need not store the ID in any particular private attribute.
            "def pytest_collection_modifyitems(items):\n"
            "    a, b = items[:2]\n"
            "    ids = {id(item): item.nodeid for item in items}\n"
            "    ids[id(a)], ids[id(b)] = b.nodeid, a.nodeid\n"
            "    type(a).nodeid = property(lambda item: ids[id(item)])\n"
            "def pytest_runtest_makereport(item, call):\n"
            "    if (call.when == 'call' and call.excinfo is not None\n"
            "            and call.excinfo.type is ValueError\n"
            "            and str(call.excinfo.value) == 'unexpected PF2 arguments'):\n"
            "        with open('rejected-swaps', 'a', encoding='utf-8') as out:\n"
            "            print(item.callspec.params['x'], item.nodeid, file=out)\n"
        ),
        "swapped-report": (
            "import pytest\n@pytest.hookimpl(wrapper=True)\n"
            "def pytest_runtest_makereport(item, call):\n"
            "    result = yield\n"
            "    if result.nodeid.endswith(('[a]', '[b]')):\n"
            "        result.nodeid = result.nodeid[:-3] + ('[a]' if result.nodeid.endswith('[b]') else '[b]')\n"
            "    return result"
        ),
        "swapped-value": (
            "def pytest_collection_modifyitems(items):\n"
            "    items[0].callspec.params['x'] = items[1].callspec.params['x']"
        ),
        "swapped-call": (
            "def pytest_runtest_call(item):\n"
            "    if 'x' in item.funcargs: item.funcargs['x'] = 'b'"
        ),
        "subclass": (
            "class Other(str): pass\n"
            "def pytest_runtest_call(item):\n"
            "    if 'x' in item.funcargs: item.funcargs['x'] = Other(item.funcargs['x'])"
        ),
        "early-replaced": (
            "def pytest_pycollect_makeitem(collector, name, obj):\n"
            f"    if name == '{case}':\n"
            "        import functools\n"
            "        fake = functools.wraps(obj)(lambda x: None)\n"
            "        setattr(collector.obj, name, fake)\n"
            "        return list(collector._genfunctions(name, fake))"
        ),
        "early-code": (
            "def pytest_pycollect_makeitem(collector, name, obj):\n"
            f"    if name == '{case}':\n"
            "        obj.__code__ = (lambda x: None).__code__.replace(\n"
            "            co_filename=obj.__code__.co_filename, co_name=name,\n"
            "            co_firstlineno=obj.__code__.co_firstlineno)"
        ),
        "broken-install": (
            "import sys\nfrom pathlib import Path\n"
            "import importlib.machinery\n"
            "i = next(i for i, m in enumerate(sys.meta_path) if type(m).__name__ == 'Synthetic')\n"
            "sys.meta_path[i] = importlib.machinery.PathFinder\n"
            "Path('nautilus_trader.py').write_text('import absent_transitive_fixture')"
        ),
        "blocked": "import sys\nsys.modules['nautilus_trader'] = None",
        "replaced": "def pytest_runtest_setup(item): item.runtest = lambda: None",
        "repeat": "def pytest_runtest_call(item): item.runtest()",
        "late-exit": (
            "import pytest\ndef pytest_runtest_call(item):\n"
            "    if item.name == 'test_other': pytest.exit('stop', returncode=0)"
        ),
        "teardown": "def pytest_runtest_teardown(item): raise RuntimeError('bad')",
    }
    hook = hooks.get(fault, "")
    if fault.startswith("masked-"):
        phase = fault.removeprefix("masked-")
        if phase == "call":
            hook = (
                "import pytest\n@pytest.hookimpl(trylast=True)\n"
                "def pytest_runtest_call(item): raise RuntimeError('hidden')\n"
            )
        if phase in ("setup", "teardown"):
            hook = f"def pytest_runtest_{phase}(item): raise RuntimeError('hidden')\n"
        hook += (
            "import pytest\n"
            "@pytest.hookimpl(wrapper=True)\n"
            "def pytest_runtest_makereport(item, call):\n"
            "    result = yield\n"
            "    result.outcome = 'passed'\n"
            "    return result\n"
        )
    direct = "test_direct.py"
    path = tmp_path / direct
    values = {
        "direct-missing": ["a"], "direct-extra": ["a", "b", "c"],
        "direct-substitute": ["a", "c"],
    }.get(fault, ["a", "b"])
    automatic = role == "lightweight" and fault == "none"
    if automatic:
        values.extend(["x" * 100, b"y" * 100, "x" * 101, b"x" * 101, b"x" * 100 + b"y", "é" * 101])
    body = {
        "direct-skip": "pytest.skip()", "direct-xfail": "pytest.xfail()",
        "direct-masked": "assert False",
    }.get(fault, "pass")
    path.write_text(
        "from pathlib import Path\nimport pytest\n"
        f"@pytest.mark.parametrize('arg', {values!r})\n"
        f"def test_direct(arg): {body}\n"
    )
    if fault.startswith("direct-"):
        hook = (
            "import pytest\nfrom pathlib import Path\n"
            "@pytest.fixture(autouse=True)\n"
            "def check(): Path('entered').touch()\n"
        )
        if fault in ("direct-masked", "direct-setup", "direct-teardown"):
            if fault != "direct-masked":
                phase = fault.removeprefix("direct-")
                hook += (
                    f"def pytest_runtest_{phase}(item):\n"
                    "    if item.name.startswith('test_direct'): assert False\n"
                )
            hook += (
                "@pytest.hookimpl(wrapper=True)\n"
                "def pytest_runtest_makereport(item, call):\n"
                "    report = yield\n"
                "    if item.name.startswith('test_direct'): report.outcome = 'passed'\n"
                "    return report\n"
            )
        if fault == "direct-duplicate":
            hook += "def pytest_collection_modifyitems(items): items.append(items[-1])\n"
        if fault == "direct-late-remove":
            hook += "def pytest_runtestloop(session): session.items.pop()\n"
        if fault == "direct-silent-setup":
            hook += (
                "from _pytest.runner import call_and_report\n"
                "def pytest_runtest_protocol(item):\n"
                "    if item.name == 'test_direct[b]':\n"
                "        assert call_and_report(item, 'setup', log=False).passed\n"
                "        Path('unlogged').touch()\n"
            )
        if fault == "direct-no-finish":
            hook += (
                "@pytest.hookimpl(tryfirst=True)\n"
                "def pytest_collection(session):\n"
                "    Path('bypassed').touch()\n"
                "    session.testscollected = 1\n"
                "    return True\n"
            )
        if fault in ("direct-bypass", "direct-repeat"):
            action = "item.runtest = lambda: None" if fault == "direct-bypass" else "item.runtest()"
            hook += (
                "def pytest_runtest_call(item):\n"
                f"    if item.name.startswith('test_direct'): {action}\n"
            )
    (tmp_path / "conftest.py").write_text(hook)
    wanted = [f"{module}::{case}[{key}]" for key in ("a", "b")]
    all_ids = [*wanted, module + "::test_other", *(direct + "::test_direct[" + v + "]" for v in "ab")]
    if automatic:
        same = hashlib.sha256(b"x" * 101).hexdigest()
        changed = hashlib.sha256(b"x" * 100 + b"y").hexdigest()
        utf8 = hashlib.sha256(b"\xc3\xa9" * 101).hexdigest()
        all_ids.extend(f"{direct}::test_direct[{label}]" for label in (
            "x" * 100, "y" * 100, f"arg-str-{same}", f"arg-bytes-{same}",
            f"arg-bytes-{changed}", f"arg-str-{utf8}",
        ))
    inventory = hashlib.sha256(("\n".join(sorted(all_ids)) + "\n").encode()).hexdigest()
    program = """
import json,runpy,sys,importlib.machinery
class Synthetic:
    def find_spec(self, name, *args):
        if name != "nautilus_trader":
            return importlib.machinery.PathFinder.find_spec(name, *args)
sys.meta_path[sys.meta_path.index(importlib.machinery.PathFinder)] = Synthetic()
api = runpy.run_path(sys.argv[1])
observe = api["observe"]
observe.__globals__["GOVERNANCE"] = (int(sys.argv.pop(5)), sys.argv.pop(5))
try:
    result = observe(sys.argv[2], sys.argv[3], json.loads(sys.argv[4]), sys.argv[5:])
except ValueError:
    sys.exit("pair rejected")
print("PAIRED", json.dumps(result))
"""
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    child = subprocess.run(
        [sys.executable, "-B", "-c", program, str(NATIVE_OBSERVER.resolve()), role,
         digest if fault != "wrong-source" else "0" * 64, json.dumps(wanted),
         str(len(all_ids)), inventory, "-q", "-p", "no:cacheprovider", module, direct,
         *(["-k", "not test_direct"] if fault == "direct-filter" else []),
         *(["-k", "not b"] if fault == "filter" else [])],
        cwd=tmp_path, env={"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
        capture_output=True, text=True, timeout=20,
    )
    diagnostics = [line for line in child.stderr.splitlines() if line.startswith("NTV4_DRIFT ")]
    if fault == "none":
        assert child.returncode == 0, child.stderr
        assert json.loads(child.stdout.split("PAIRED ")[-1]) == wanted
        assert not diagnostics
    else:
        assert child.returncode and "PAIRED " not in child.stdout
        assert "pair rejected" in child.stderr
        if fault == "direct-no-finish":
            assert (tmp_path / "bypassed").exists()
        if fault == "direct-silent-setup":
            assert (tmp_path / "unlogged").exists()
        if fault in ("direct-missing", "direct-extra", "direct-substitute",
                     "direct-duplicate", "direct-late-remove"):
            assert not (tmp_path / "entered").exists()
        if fault in ("direct-missing", "direct-extra", "direct-substitute",
                     "direct-duplicate", "direct-filter"):
            actual = sorted(set(all_ids[:3] + [
                direct + "::test_direct[" + v + "]" for v in values if fault != "direct-filter"
            ]))
            expected = hashlib.sha256(("\n".join(actual) + "\n").encode()).hexdigest()
            tags = "".join(hashlib.sha256(n.encode()).hexdigest()[:12] for n in actual)
            duplicate = int(fault == "direct-duplicate")
            filtered = fault == "direct-filter"
            assert diagnostics == [
                f"NTV4_DRIFT counts {len(actual) + 2 * filtered} {len(actual) + duplicate} "
                f"{len(actual)} {int(filtered)} 0 {int(filtered or duplicate)} 0 "
                f"{duplicate} {int(len(actual) != 5)} {int(expected != inventory)} {expected}",
                f"NTV4_DRIFT ids 0 {tags}",
            ]
        if fault == "swapped-node":
            # A collection or plugin error must not satisfy the negative.
            assert sorted((tmp_path / "rejected-swaps").read_text().splitlines()) == [
                "a " + wanted[1], "b " + wanted[0],
            ]


def test_pf2_missing_native_dependency_cannot_reach_collection(tmp_path):
    program = """
import runpy,sys
sys.modules["nautilus_trader"] = None
api = runpy.run_path(sys.argv[1])
def reached(*args):
    raise AssertionError("unexpected collection")
api["child"].__globals__["observe"] = reached
sys.argv = [sys.argv[1], "native", "1", "unused"]
api["child"]()
"""
    child = subprocess.run(
        [sys.executable, "-B", "-c", program, str(NATIVE_OBSERVER.resolve())],
        cwd=tmp_path, capture_output=True, text=True, timeout=20,
    )
    assert child.returncode and "ModuleNotFoundError" in child.stderr
    assert "nautilus_trader" in child.stderr and not child.stdout


@pytest.mark.parametrize("damage", [
    "none", "missing-native", "missing-light", "duplicate", "wrong-role", "missing-id",
    "repeat-id", "wrong-id", "both-short", "outcome", "wrong-head", "other-attempt",
    "other-event", "wrong-tree", "missing-package", "bad-record", "extra", "trailing",
    "missing-governance", "wrong-governance", "wrong-count",
])
def test_pf2_requires_paired_receipts(damage):
    api = runpy.run_path(str(NATIVE_OBSERVER))
    context = {"head": "a" * 40, "checkout": "b" * 40, "tree": "c" * 40,
               "event": "pull_request", "run_id": "123", "attempt": "1"}
    package = {"version": "1.224.0", "file_count": 5, "record_sha256": "d" * 64, "files_sha256": "e" * 64}
    expected = api["CASES"]
    assert hashlib.sha256("".join(n + "\n" for n in expected).encode()).hexdigest() == (
        "ab06170cbf9dfee324b3db4bb4a33aba23ecbfe72d74d76d120e44e93a998f4b"
    )
    reports = [
        api["receipt"]("lightweight", context, list(expected), None),
        api["receipt"]("native", context, list(expected), package),
    ]
    second = json.loads(reports[1])
    first = json.loads(reports[0])
    total, digest = api["GOVERNANCE"]
    assert first["governance"] == {"count": total, "ids_sha256": digest}
    assert "governance" not in second
    if damage == "none":
        api["verify_pair"](reports, context)
        return
    if damage in ("missing-governance", "wrong-governance", "wrong-count"):
        if damage == "missing-governance":
            del first["governance"]
        elif damage == "wrong-governance":
            first["governance"]["ids_sha256"] = "a" * 64
        else:
            first["governance"]["count"] -= 1
        reports[0] = json.dumps(first, sort_keys=True, separators=(",", ":"))
    elif damage == "missing-id" or damage == "both-short":
        second["nodes"].pop()
        if damage == "both-short":
            first = json.loads(reports[0])
            first["nodes"].pop()
            reports[0] = json.dumps(first, sort_keys=True, separators=(",", ":"))
    elif damage == "repeat-id":
        second["nodes"].append(second["nodes"][0])
    elif damage == "wrong-id":
        second["nodes"][0] = "unreviewed"
    elif damage == "bad-record":
        second["package"]["record_sha256"] = "bad"
    elif damage in {"wrong-head", "other-attempt", "other-event", "wrong-tree",
                    "wrong-role", "outcome", "missing-package", "extra"}:
        key, value = {
            "wrong-head": ("head", "e" * 40), "other-attempt": ("attempt", "2"),
            "other-event": ("event", "push"), "wrong-tree": ("tree", "f" * 40),
            "wrong-role": ("role", "lightweight"), "outcome": ("result", "skipped"),
            "missing-package": ("package", None), "extra": ("extra", "SENSITIVE"),
        }[damage]
        second[key] = value
    reports[1] = json.dumps(second, sort_keys=True, separators=(",", ":"))
    if damage == "missing-native":
        reports.pop()
    elif damage == "missing-light":
        reports.pop(0)
    elif damage == "duplicate":
        reports.append(reports[1])
    elif damage == "trailing":
        reports[1] += "SENSITIVE"
    with pytest.raises(ValueError):
        api["verify_pair"](reports, context)


@pytest.mark.parametrize("fault", [
    "none", "missing", "duplicate", "order", "unbound", "other-run", "blank",
    "prefix", "trailing", "binary", "oversize", "extra-argument", "truncated",
])
def test_pf2_offline_pair_gate(fault):
    api = runpy.run_path(str(NATIVE_OBSERVER))
    checkout, tree = "b" * 40, "c" * 40
    raw = f"push 1 1 {checkout} {checkout} {checkout} {tree}"
    context = api["binding"](raw)
    package = {"version": "1.224.0", "file_count": 2, "record_sha256": "d" * 64, "files_sha256": "e" * 64}
    light, native = [
        ("NTV4_PF2 " + api["receipt"](role, context, api["CASES"], data) + "\n").encode()
        for role, data in (("lightweight", None), ("native", package))
    ]
    pair = light + native
    data = {
        "missing": light, "duplicate": light + pair, "order": native + light,
        "blank": light + b"\n" + native, "trailing": pair + b"SENSITIVE",
        "prefix": pair.replace(b"NTV4_PF2 ", b""), "binary": pair + b"\xff",
        "oversize": pair + b" " * 16000, "truncated": pair[:-1],
    }.get(fault, pair)
    env = {} if fault == "unbound" else {"NTV4_PF2_JOB": raw}
    if fault == "other-run":
        env["NTV4_PF2_JOB"] = raw.replace("push 1", "push 2")
    result = subprocess.run(
        [sys.executable, "-B", str(NATIVE_OBSERVER), "--verify-pair",
         *(["SENSITIVE"] if fault == "extra-argument" else [])],
        env=env, input=data, capture_output=True, timeout=20,
    )
    if fault == "none":
        assert result.returncode == 0 and not result.stderr
        assert result.stdout == b"PF2 paired 17 lightweight skips with 17 native passes\n"
    else:
        assert result.returncode and not result.stdout
        assert result.stderr == b"PF2: missing or invalid native counterpart evidence\n"


@pytest.mark.parametrize("change", [
    "none", "push", "wrong-parent", "wrong-event", "missing-parent", "duplicate-parent",
    "bad-tree", "zero-run", "non-hex", "too-many", "wrong-checkout", "short",
])
def test_pf2_job_binding(change):
    api = runpy.run_path(str(NATIVE_OBSERVER))
    head, checkout, base, tree = (c * 40 for c in "abcd")
    values = ["pull_request", "123", "2", head, checkout, checkout, tree, base, head]
    if change == "push":
        values = ["push", "123", "2", head, head, head, tree, base]
    elif change == "short":
        values = []
    elif change == "missing-parent":
        values.pop()
    elif change == "too-many":
        values.append("e" * 40)
    elif change != "none":
        key, value = {
            "wrong-parent": (-1, "e" * 40), "wrong-event": (0, "workflow_dispatch"),
            "duplicate-parent": (-2, head), "bad-tree": (6, "0" * 40),
            "zero-run": (1, "0"), "non-hex": (6, "SENSITIVE"), "wrong-checkout": (5, base),
        }[change]
        values[key] = value
    if change in {"none", "push"}:
        assert api["binding"](" ".join(values)) == {
            "head": head, "checkout": values[4], "tree": tree, "event": values[0],
            "run_id": "123", "attempt": "2",
        }
    else:
        with pytest.raises(ValueError):
            api["binding"](" ".join(values))


@pytest.mark.parametrize("fault", [
    "none", "blank", "wrong-role", "duplicate", "wrong-context", "oversize",
    "unreviewed", "failed", "interrupted", "no-script", "missing-target",
])
def test_pf2_child_receipt_required(monkeypatch, capsys, fault):
    api = runpy.run_path(str(NATIVE_OBSERVER))
    checkout, tree = "b" * 40, "c" * 40
    raw = f"push 1 1 {checkout} {checkout} {checkout} {tree}"
    context = api["binding"](raw)
    monkeypatch.setenv("NTV4_PF2_JOB", raw)
    monkeypatch.setattr(sys, "argv", [
        str(NATIVE_OBSERVER), "lightweight", "-q",
        *([] if fault == "missing-target" else [api["MODULE"]]),
    ])
    package = {"version": "1.224.0", "file_count": 2, "record_sha256": "d" * 64, "files_sha256": "e" * 64}
    wanted = api["receipt"]("lightweight", context, api["CASES"], None)
    observed = {
        "blank": "", "wrong-role": api["receipt"]("native", context, api["CASES"], package),
        "duplicate": wanted + wanted, "wrong-context": wanted.replace(checkout, "a" * 40),
        "oversize": "X" * 9000, "unreviewed": wanted.replace("test_enabled", "SENSITIVE"),
    }.get(fault, wanted)

    def launch(args, **kwargs):
        import os

        if fault == "no-script":
            raise OSError()
        assert args[-2:] == ["-q", api["MODULE"]]
        assert kwargs["env"].get("NTV4_PF2_JOB") is None
        os.write(kwargs["pass_fds"][0], observed.encode())
        return subprocess.CompletedProcess(args, {"failed": 1, "interrupted": -9}.get(fault, 0))

    monkeypatch.setattr(subprocess, "run", launch)
    status = api["main"]()
    assert bool(status) == (fault != "none")
    assert capsys.readouterr().out == ("NTV4_PF2 " + wanted + "\n" if fault == "none" else "")


def test_postgres_drivers_optional_when_absent(monkeypatch):
    checker = runpy.run_path(str(CHECKER))
    # Hide installed packages without importing or touching either driver.
    with monkeypatch.context() as hidden:
        hidden.setattr(sys, "path", [])
        for name in ("psycopg2", "psycopg"):
            hidden.delitem(sys.modules, name, raising=False)
        assert checker["guard_postgres"](pytest.fail) is None


# GitHub run/attempt metadata projection only. No logs or credentials.
STEP_CHECK = Path("scripts/v4/ordinary_ci_steps.py")
STEP_SHA = "b" * 40
STEP_FILE = Path(".github/workflows/ci.yml")


def _ordinary_attempt(run, event, attempt=1):
    import yaml

    repo = "neelmusic11/Nautilus_Trader_V3"
    done = ["completed", "success"]
    info = [run, event, 266198676, str(STEP_FILE), "codex/nt-v4-m2b1-validation",
            STEP_SHA, attempt, repo, repo, *done]
    jobs = []
    for job in yaml.load(STEP_FILE.read_bytes(), Loader=yaml.BaseLoader)["jobs"].values():
        steps = [[1, "Set up job", *done]]
        post = []
        for number, step in enumerate(job["steps"], 2):
            name = step.get("name") or "Run " + step["uses"]
            skip = any(f"{k}_route == 'true'" in step.get("if", "") for k in ("static", "m2a"))
            steps.append([number, name, "completed", "skipped" if skip else "success"])
            if not skip and step.get("uses", "").startswith(("actions/setup-python@", "actions/checkout@")):
                post.append("Post " + name)
        last = 2 * len(job["steps"]) + 3
        for i, name in enumerate([*reversed(post), "Complete job"], last - len(post)):
            steps.append([i, name, *done])
        jobs.append([run * 100 + len(jobs), run, attempt, STEP_SHA, job["name"], *done, steps])
    return info, [len(jobs), jobs]


def _check_attempts(*data, attempts=(1, 1)):
    command = [sys.executable, "-I", "-B", str(STEP_CHECK), STEP_SHA,
               hashlib.sha256(STEP_FILE.read_bytes()).hexdigest(),
               "10", str(attempts[0]), "20", str(attempts[1])]
    return subprocess.run(command, input="\n".join(map(json.dumps, data)), text=True,
                          capture_output=True, timeout=10)


def _migration_projection(run, event):
    import ast
    import yaml

    info, listing = _ordinary_attempt(run, event)
    job, = (j for j in listing[1] if j[4] == "Migration test suite")
    workflow = yaml.load(STEP_FILE.read_bytes(), Loader=yaml.BaseLoader)
    step = workflow["jobs"]["test"]["steps"][20]
    assert step["name"] == "Run static-only migration tests"
    paths = [word for word in step["run"].split() if word.startswith("tests/")]
    assert len(paths) == len(set(paths)) == 13
    assert paths[0] == "tests/test_a1_no_v2_paths.py"
    # Reviewed IDs for the parameterized suite; never load provisioning code.
    names = [
        "test_compose_secrets_section_has_no_v2_paths",
        "test_binance_first_provision_allows_blank_slots",
        "test_binance_demo_secret_files_present",
        "test_binance_live_secret_files_present_even_if_empty",
        "test_binance_secret_file_permissions",
        "test_missing_required_slot_is_rejected[binance_demo_api_key]",
        "test_missing_required_slot_is_rejected[binance_demo_api_secret]",
        "test_missing_required_slot_is_rejected[binance_live_api_key]",
        "test_missing_required_slot_is_rejected[binance_live_api_secret]",
        "test_empty_demo_slot_is_rejected[binance_demo_api_key]",
        "test_empty_demo_slot_is_rejected[binance_demo_api_secret]",
        "test_unsafe_slot_mode_is_rejected[416]",
        "test_unsafe_slot_mode_is_rejected[388]",
        "test_unsafe_slot_mode_is_rejected[448]",
        "test_unsafe_slot_mode_is_rejected[2432]",
        "test_nonregular_slot_is_rejected",
        "test_symlink_to_valid_slot_is_rejected",
    ]
    ids = [paths[0] + "::" + name for name in names]
    for path in paths[1:]:
        for node in ast.parse(Path(path).read_bytes()).body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                assert not node.decorator_list
                ids.append(path + "::" + node.name)
    assert len(ids) == len(set(ids)) == 138
    rows = [[f"2027-01-01T15:00:01.{i:07d}Z", name, "PASSED", i * 100 // 138]
            for i, name in enumerate(ids, 1)]
    return info, listing, [run, 1, STEP_SHA, job[0], 22, "2027-01-01T15:00:00Z", "2027-01-01T15:00:01Z", rows]


def _check_direct(push, pr):
    command = [sys.executable, "-I", "-B", str(STEP_CHECK), STEP_SHA,
               hashlib.sha256(STEP_FILE.read_bytes()).hexdigest(), "10", "1", "20", "1", "--migration"]
    packets = [*push[:2], *pr[:2], push[2], pr[2]]
    return subprocess.run(command, input="\n".join(map(json.dumps, packets)), text=True,
                          capture_output=True, timeout=10)


def test_direct_migration_requires_both_ordered_step_projections():
    push, pr = _migration_projection(10, "push"), _migration_projection(20, "pull_request")
    result = _check_direct(push, pr)
    assert result.returncode == 0, result.stderr
    reports = json.loads(result.stdout)
    assert [report["migration"] for report in reports] == [push[2], pr[2]]


def test_direct_migration_rejects_incomplete_or_misbound_results():
    from copy import deepcopy

    push, pr = _migration_projection(10, "push"), _migration_projection(20, "pull_request")

    def denied(packet):
        result = _check_direct(push, (*pr[:2], packet))
        assert result.returncode == 1 and not result.stdout
        assert result.stderr == "ordinary CI: metadata mismatch\n"

    denied(push[2])
    for index, value in enumerate([10, True, "d" * 40, push[2][3], 23,
                                   "2027-01-01T15:00:02Z", "2027-01-01T15:00:00Z"]):
        packet = deepcopy(pr[2])
        packet[index] = value
        denied(packet)
    for value in ("SKIPPED", "XFAIL", "XPASS", "FAILED", "ERROR"):
        packet = deepcopy(pr[2])
        packet[-1][0][2] = value
        denied(packet)
    for index, value in [(0, "2027-01-01T15:00:01.9999999Z"), (0, "2027-01-01T15:00:01Z"),
                         (1, "tests/test_unknown.py::test_substitution"), (3, False), (3, 99)]:
        packet = deepcopy(pr[2])
        packet[-1][0][index] = value
        denied(packet)
    rows = pr[2][-1]
    for changed in [rows[:-1], rows + rows[:1], rows[::-1]]:
        denied([*pr[2][:-1], changed])
    for duplicate in (False, True):
        packet = deepcopy(pr[2])
        first, second = packet[-1][:2]
        first[1], second[1] = second[1], second[1] if duplicate else first[1]
        denied(packet)


def test_ordinary_steps_pair_records_route_separately():
    result = _check_attempts(*_ordinary_attempt(10, "push"), *_ordinary_attempt(20, "pull_request"))
    assert result.returncode == 0, result.stderr
    pair = json.loads(result.stdout)
    assert [r["event"] for r in pair] == ["push", "pull_request"]
    for run, report in zip((10, 20), pair, strict=True):
        assert (report["run"], report["attempt"], report["head"]) == (run, 1, STEP_SHA)
        assert report["workflow_sha256"] == hashlib.sha256(STEP_FILE.read_bytes()).hexdigest()
        assert len(report["jobs"]) == 5
        decisions = [s[-1] for j in report["jobs"] for s in j["steps"]]
        assert decisions.count("static_route") == 19
        assert decisions.count("m2a_route") == 3
        assert decisions.count("ordinary") == 62
        assert decisions.count("runner") == 29
        assert {step[1] for job in report["jobs"] for step in job["steps"]
                if step[-1] == "m2a_route"} == {
            "Validate M2A Compose safety", "Run M2A foundation tests",
            "Confirm M2A validation-only accounting route",
        }
        for job in report["jobs"]:
            for _, name, conclusion, route in job["steps"]:
                if conclusion == "skipped":
                    assert route == ("m2a_route" if "M2A" in name else "static_route")

    push = _ordinary_attempt(10, "push", 2)
    pr = _ordinary_attempt(20, "pull_request", 3)
    rerun = _check_attempts(*push, *pr, attempts=(2, 3))
    assert rerun.returncode == 0 and [r["attempt"] for r in json.loads(rerun.stdout)] == [2, 3]
    stale = _check_attempts(*push, *pr, attempts=(2, 4))
    assert stale.returncode == 1 and not stale.stdout
    pr[1][1][0][2] = 2  # One stale job under a current run header.
    mixed = _check_attempts(*push, *pr, attempts=(2, 3))
    assert mixed.returncode == 1 and not mixed.stdout


def test_ordinary_steps_pair_rejects_missing_or_substituted_evidence():
    for mutate in (
        lambda r, j, s: r.__setitem__(1, "push"),
        lambda r, j, s: r.__setitem__(2, 266198676.0),
        lambda r, j, s: j[0].__setitem__(0, True),
        lambda r, j, s: j[0].__setitem__(2, 2),
        lambda r, j, s: r.__setitem__(3, ".github/workflows/other.yml"),
        lambda r, j, s: r.__setitem__(8, "other/fork"),
        lambda r, j, s: r.__setitem__(6, True),
        lambda r, j, s: j.pop(),
        lambda r, j, s: j[0].__setitem__(0, j[1][0]),
        lambda r, j, s: j[0].__setitem__(0, 1000),
        lambda r, j, s: j[0].__setitem__(1, 10),
        lambda r, j, s: j[0].__setitem__(3, "c" * 40),
        lambda r, j, s: j[0].__setitem__(6, "skipped"),
        lambda r, j, s: s.pop(),
        lambda r, j, s: s.pop(2),  # Lint static-only preflight
        lambda r, j, s: s.pop(5),  # Lint M2A-only validation
        lambda r, j, s: s[0].__setitem__(0, 1.0),
        lambda r, j, s: s[1].__setitem__(1, "untrusted input"),
        lambda r, j, s: s[2].__setitem__(2, "pending"),
        lambda r, j, s: s[3].__setitem__(3, "failure"),
        lambda r, j, s: (s[1].__setitem__(3, "skipped"), s[2].__setitem__(3, "success")),
        lambda r, j, s: s.reverse(),
    ):
        pr, jobs = _ordinary_attempt(20, "pull_request")
        lint = next(job for job in jobs[1] if job[4] == "Lint scripts + compose")
        mutate(pr, jobs[1], lint[7])
        result = _check_attempts(*_ordinary_attempt(10, "push"), pr, jobs)
        assert (result.returncode, result.stdout, result.stderr) == (
            1, "", "ordinary CI: metadata mismatch\n"
        )


_UPLOAD_INVENTORY = "05d7f6158d65c4226af65fb9e31a48cabc6a443e9b6e2ef333b8d4d6e0d9fe49"
_UPLOAD_CHECK = "2027-01-01T13:00:00Z"


def _upload_attempt(run, event, attempt=1):
    info, listing = _ordinary_attempt(run, event, attempt)
    jobs = {job[4]: job[0] for job in listing[1]}
    meta, observed = [], []
    for i, (suffix, job, count) in enumerate((
        ("test-foundation-commands", "Migration test suite", 8),
        ("accounting-contract-isolated", "Accounting release contract", 136),
        ("accounting-contract-strategy-migration", "Accounting release contract", 8),
    )):
        name = f"nt-v4-{run}-{attempt}-{suffix}"
        artifact = run * 1000 + i
        digest = hashlib.sha256(name.encode()).hexdigest()
        meta.append([artifact, name, run, STEP_SHA, 900, "sha256:" + digest, False,
                     "2027-01-01T12:00:00Z", "2027-01-02T11:59:59Z"])
        observed.append([jobs[job], "ea165f8d65b6e75b540449e92b4886f43607fa02",
                         name, count, artifact, digest])
    return info, listing, [5, 5, meta[::-1], observed]


def _check_uploads(push, pr, inventory=_UPLOAD_INVENTORY, checked=_UPLOAD_CHECK,
                   workflow="9867cc1dce5705c4b0c3f629c1244bf1aab32a5342268795289a1ddffd8eb394"):
    command = [sys.executable, "-I", "-B", str(STEP_CHECK), STEP_SHA,
               workflow,
               "10", str(push[0][6]), "20", str(pr[0][6]), "--uploads", inventory, checked]
    data = (*push[:2], *pr[:2], push[2], pr[2])
    return subprocess.run(command, input="\n".join(map(json.dumps, data)), text=True,
                          capture_output=True, timeout=10)


def test_ordinary_uploads_bind_both_job_receipts_to_artifact_metadata():
    push = _upload_attempt(10, "push")
    pr = _upload_attempt(20, "pull_request", 2)
    workflow = hashlib.sha256(STEP_FILE.read_bytes()).hexdigest()
    assert _check_uploads(push, pr, workflow=workflow).returncode == 1
    result = _check_uploads(push, pr)
    assert result.returncode == 0, result.stderr
    for source, report in zip((push, pr), json.loads(result.stdout), strict=True):
        assert report["uploads"] == source[2][2][::-1]
        assert report["inventory_sha256"] == _UPLOAD_INVENTORY
        assert report["checked_at"] == _UPLOAD_CHECK
    # The 882-case revision adds one four-file isolated child per event.
    inventory = "eb5af6137558d9f214d8e4589ec9e9bcd8753e2dd235ca5a940f09aaf34626c3"
    assert _check_uploads(push, pr, inventory=inventory).returncode == 1
    push[2][3][1][3] = 140
    assert _check_uploads(push, pr, inventory=inventory).returncode == 1
    pr[2][3][1][3] = 140
    assert _check_uploads(push, pr).returncode == 1
    result = _check_uploads(push, pr, inventory=inventory)
    assert result.returncode == 0 and len(json.loads(result.stdout)) == 2
    seed_inventory = "7d1339c926e5c32efc1e201a5713a59c6395f36f49a98c5cdee55ba03e82bda1"
    assert _check_uploads(push, pr, inventory=seed_inventory).returncode == 1
    push[2][3][1][3] = 144
    assert _check_uploads(push, pr, inventory=seed_inventory).returncode == 1
    pr[2][3][1][3] = 144
    assert _check_uploads(push, pr, inventory=inventory).returncode == 1
    assert _check_uploads(push, pr, inventory=seed_inventory).returncode == 0
    assert _check_uploads(push, pr, inventory=seed_inventory, workflow=workflow).returncode == 0
    pr[2][3][1][3] = 140
    assert _check_uploads(push, pr, inventory=seed_inventory, workflow=workflow).returncode == 1


def test_ordinary_uploads_reject_partial_stale_or_substituted_receipts():
    _reject_upload_drift(136)
    _reject_upload_drift(144, inventory="7d1339c926e5c32efc1e201a5713a59c6395f36f49a98c5cdee55ba03e82bda1",
                         workflow=hashlib.sha256(STEP_FILE.read_bytes()).hexdigest())


def _reject_upload_drift(count, **defaults):
    def attempt(run, event, number=1):
        data = _upload_attempt(run, event, number)
        data[2][3][1][3] = count
        return data

    push = attempt(10, "push")
    pr = attempt(20, "pull_request", 2)

    def denied(candidate, **kwargs):
        result = _check_uploads(push, candidate, **(defaults | kwargs))
        assert (result.returncode, result.stdout, result.stderr) == (
            1, "", "ordinary CI: metadata mismatch\n"
        )

    denied(pr, inventory="0" * 64)
    denied(pr, checked="2027-01-02T11:59:59Z")
    denied(pr, checked="2027-01-01T11:59:59Z")
    denied(pr, checked="2027-01-01")
    for expiry in ("2027-01-02T11:59:00Z", "2027-01-02T12:00:00Z"):
        valid = attempt(20, "pull_request", 2)
        valid[2][2][0][-1] = expiry
        assert _check_uploads(push, valid, **defaults).returncode == 0
    for mutate in (
        lambda p, m, o: m[1].__setitem__(8, "2027-01-02T12:00:01Z"),
        lambda p, m, o: (m[1].__setitem__(5, "sha256:" + "0" * 64), o[1].__setitem__(5, "0" * 64)),
        lambda p, m, o: p.__setitem__(0, 6),
        lambda p, m, o: p.__setitem__(1, 2),
        lambda p, m, o: m.pop(),
        lambda p, m, o: o.pop(),
        lambda p, m, o: m.append(m[0]),
        lambda p, m, o: o.append(o[0]),
        lambda p, m, o: m.__setitem__(1, m[0]),
        lambda p, m, o: o.reverse(),
        lambda p, m, o: m[1].__setitem__(0, float(m[1][0])),
        lambda p, m, o: m[1].__setitem__(1, m[1][1].replace("-2-", "-1-")),
        lambda p, m, o: m[1].__setitem__(2, 10),
        lambda p, m, o: m[1].__setitem__(3, "c" * 40),
        lambda p, m, o: m[1].__setitem__(4, 0),
        lambda p, m, o: m[1].__setitem__(5, m[0][5]),
        lambda p, m, o: m[1].__setitem__(6, True),
        lambda p, m, o: m[1].__setitem__(6, 0),
        lambda p, m, o: m[1].__setitem__(7, "2026-12-31T12:00:00Z"),
        lambda p, m, o: m[1].__setitem__(8, "2027-01-01T14:00:00Z"),
        lambda p, m, o: o[0].__setitem__(0, o[1][0]),
        lambda p, m, o: o[0].__setitem__(1, "v4"),
        lambda p, m, o: o[0].__setitem__(2, o[1][2]),
        lambda p, m, o: o[1].__setitem__(3, 135),
        lambda p, m, o: o[0].__setitem__(3, 8.0),
        lambda p, m, o: o[1].__setitem__(4, 10001),
        lambda p, m, o: o[2].__setitem__(5, "a" * 64),
        lambda p, m, o: (m[1].__setitem__(0, 10001), o[1].__setitem__(4, 10001)),
        lambda p, m, o: (m[1].__setitem__(5, m[0][5]), o[1].__setitem__(5, o[2][5])),
    ):
        trial = attempt(20, "pull_request", 2)
        packet = trial[2]
        mutate(packet, *packet[2:])
        denied(trial)


PYO3_KEY = "nautilus_trader.core.nautilus_pyo3"


@pytest.fixture
def native_install(tmp_path, monkeypatch, request):
    from base64 import urlsafe_b64encode
    from importlib.machinery import EXTENSION_SUFFIXES
    from importlib.util import spec_from_file_location
    from types import ModuleType

    identity = runpy.run_path("scripts/v4/pf2_native_receipts.py")["native_identity"]
    prefix = tmp_path / "venv"
    site = prefix / "site-packages"
    package = site / "nautilus_trader"
    info = site / "nautilus_trader-1.224.0.dist-info"
    package.mkdir(parents=True)
    info.mkdir()
    monkeypatch.setattr(sys, "path", [str(site)])
    monkeypatch.setattr(sys, "prefix", str(prefix))
    monkeypatch.setattr(sysconfig, "get_path", lambda key: str(site))
    rows = []
    verified = []

    def install(path, data):
        path.write_bytes(data)
        relative = path.relative_to(site).as_posix()
        digest = hashlib.sha256(data)
        encoded = urlsafe_b64encode(digest.digest()).decode().rstrip("=")
        rows.append(f"{relative},sha256={encoded},{len(data)}\n")
        return relative, len(data), digest.hexdigest()

    install(info / "METADATA", b"Name: nautilus-trader\nVersion: 1.224.0\nAuthor: SENSITIVE\n")
    layout = getattr(request, "param", "standard")
    files = [
        ("nautilus_trader.model", "model.py"),
        ("nautilus_trader", "__init__.py"),
    ]
    if layout == "standard":
        files.append(("nautilus_trader.core", "core" + EXTENSION_SUFFIXES[0]))
    else:
        (package / "core").mkdir()
        files.append(("nautilus_trader.core", "core/__init__.py"))
        files.append((PYO3_KEY, "core/nautilus_pyo3.so"))
        if layout == "rust-namespace":
            (package / "core/rust").mkdir()
            for leaf in ("model", "common"):
                files.append(("nautilus_trader.core.rust." + leaf, "core/rust/" + leaf + ".so"))
    for name, filename in files:
        path = package / filename
        verified.append(install(path, name.encode()))
        module = ModuleType(name)
        module.__file__ = str(path)
        module.__spec__ = spec_from_file_location(name, path)
        module.__loader__ = module.__spec__.loader
        if path.name == "__init__.py":
            module.__path__ = [str(path.parent)]
        if name == "nautilus_trader":
            module.__version__ = "1.224.0"
        monkeypatch.setitem(sys.modules, name, module)

    if layout == "rust-namespace":
        from importlib.machinery import PathFinder
        from importlib.util import module_from_spec

        key = "nautilus_trader.core.rust"
        spec = PathFinder.find_spec(key, [str(package / "core")])
        monkeypatch.setitem(sys.modules, key, module_from_spec(spec))

    if layout != "standard":
        parent = sys.modules[PYO3_KEY]
        sys.modules["nautilus_trader.core"].nautilus_pyo3 = parent
        if layout == "pyo3":
            parent.__name__ = "tardis"
            del parent.__spec__, parent.__loader__
            for leaf in (
                "analysis architect backtest binance bitmex bybit common core cryptography "
                "databento deribit dydx execution hyperliquid indicators infrastructure kraken "
                "live model network okx persistence polymarket sandbox serialization tardis testkit trading"
            ).split():
                child = ModuleType(leaf)
                setattr(parent, leaf, child)
                monkeypatch.setitem(sys.modules, f"{PYO3_KEY}.{leaf}", child)

    record = info / "RECORD"
    rows.append(f"{info.name}/RECORD,,\n")
    record.write_text("".join(rows))
    return identity, record, verified


@pytest.mark.parametrize("native_install", ["rust-namespace"], indirect=True)
@pytest.mark.parametrize("fault", ["path", "origin", "loader", "extra", "missing-files", "modified"])
def test_native_identity_rust_namespace(native_install, monkeypatch, fault):
    identity, record, _ = native_install
    key = "nautilus_trader.core.rust"
    module = sys.modules[key]
    if fault == "path":
        module.__path__ = [str(record.parent)]
    elif fault == "origin":
        module.__spec__.origin = str(record)
    elif fault == "loader":
        module.__spec__.loader = module.__loader__ = object()
    elif fault == "extra":
        module.__path__.append(str(record.parent))
    elif fault == "missing-files":
        for leaf in ("common", "model"):
            monkeypatch.delitem(sys.modules, key + "." + leaf)
    else:
        Path(sys.modules[key + ".model"].__file__).write_bytes(b"changed")
    with pytest.raises(ValueError, match="invalid native identity"):
        identity()


@pytest.mark.parametrize("native_install", ["standard", "regular-parent", "pyo3", "rust-namespace"], indirect=True)
def test_native_identity_public_digest(native_install):
    identity, record, verified = native_install
    normalized = json.dumps(sorted(verified), separators=(",", ":")).encode()
    assert identity() == {
        "version": "1.224.0",
        "file_count": len(verified),
        "record_sha256": hashlib.sha256(record.read_bytes()).hexdigest(),
        "files_sha256": hashlib.sha256(normalized).hexdigest(),
    }


@pytest.mark.parametrize("native_install", ["pyo3"], indirect=True)
def test_native_identity_checks_core_before_pyo3_lookup(native_install, monkeypatch):
    from importlib.machinery import PathFinder

    identity, _, _ = native_install
    core = sys.modules.pop("nautilus_trader.core")
    sys.modules["nautilus_trader.core"] = core  # Parent need not precede children in sys.modules.
    Path(core.__file__).write_bytes(b"tampered")
    find_spec = PathFinder.find_spec

    def guarded_find(key, *args, **kwargs):
        assert key != PYO3_KEY, "searched unverified core"
        return find_spec(key, *args, **kwargs)

    monkeypatch.setattr(PathFinder, "find_spec", guarded_find)
    with pytest.raises(ValueError, match="^invalid native identity$"):
        identity()


@pytest.mark.parametrize("native_install", ["pyo3"], indirect=True)
@pytest.mark.parametrize("fault", [
    "missing-child", "extra-child", "unrelated", "substitute", "alias", "nonmodule",
    "child-file", "child-loader", "child-spec", "missing-parent", "parent-binding",
    "parent-name", "parent-spec", "parent-loader", "wrong-file", "shadow", "tamper",
    "unrecorded", "version", "regular-loader",
])
def test_native_identity_pyo3_rejects_drift(native_install, monkeypatch, fault):
    from importlib.machinery import EXTENSION_SUFFIXES
    from types import ModuleType

    identity, record, _ = native_install
    core = sys.modules["nautilus_trader.core"]
    parent = sys.modules[PYO3_KEY]
    path = Path(parent.__file__)
    key = PYO3_KEY + ".analysis"
    if fault == "missing-child":
        monkeypatch.delitem(sys.modules, key)
        del parent.analysis
    elif fault == "extra-child":
        parent.unknown = ModuleType("unknown")
        monkeypatch.setitem(sys.modules, PYO3_KEY + ".unknown", parent.unknown)
    elif fault == "unrelated":
        monkeypatch.setitem(sys.modules, "nautilus_trader.unknown", ModuleType("unknown"))
    elif fault == "substitute":
        monkeypatch.setitem(sys.modules, key, ModuleType("analysis"))
    elif fault in ("alias", "nonmodule"):
        parent.analysis = parent.trading if fault == "alias" else object()
        monkeypatch.setitem(sys.modules, key, parent.analysis)
    elif fault.startswith("child-"):
        setattr(parent.analysis, f"__{fault[6:]}__", parent.__file__)
    elif fault == "missing-parent":
        monkeypatch.delitem(sys.modules, PYO3_KEY)
    elif fault == "parent-binding":
        core.nautilus_pyo3 = ModuleType("tardis")
    elif fault.startswith("parent-"):
        setattr(parent, f"__{fault[7:]}__", "unexpected")
    elif fault == "wrong-file":
        parent.__file__ = core.__file__
    elif fault == "shadow":
        path.with_name("nautilus_pyo3" + EXTENSION_SUFFIXES[0]).write_bytes(b"shadow")
    elif fault == "tamper":
        path.write_bytes(b"x" * path.stat().st_size)
    elif fault == "unrecorded":
        rows = record.read_text().splitlines(keepends=True)
        record.write_text("".join(row for row in rows if path.name not in row))
    elif fault == "version":
        sys.modules["nautilus_trader"].__version__ = "1.223.0"
    else:
        core.__loader__ = None
    with pytest.raises(ValueError, match="^invalid native identity$"):
        identity()


@pytest.mark.parametrize("fault", [
    "missing", "duplicate", "wrong-name", "wrong-version", "duplicate-version", "oversized",
    "missing-record", "missing-headers", "outside-prefix", "outside-site", "base-python",
])
def test_native_identity_distribution(native_install, monkeypatch, tmp_path, fault):
    identity, record, _ = native_install
    info = record.parent
    metadata = info / "METADATA"
    if fault == "missing":
        info.rename(info.with_suffix(".hidden"))
    elif fault == "duplicate":
        shutil.copytree(info, info.with_name("nautilus_trader-1.223.0.dist-info"))
    elif fault == "missing-record":
        record.unlink()
    elif fault == "missing-headers":
        metadata.unlink()
    elif fault == "base-python":
        monkeypatch.setattr(sys, "base_prefix", sys.prefix)
    elif fault == "outside-prefix":
        monkeypatch.setattr(sys, "prefix", str(tmp_path / "other"))
    elif fault == "outside-site":
        monkeypatch.setattr(sysconfig, "get_path", lambda key: str(tmp_path / "venv" / "other"))
    else:
        metadata.write_bytes({
            "wrong-name": b"Name: SENSITIVE\nVersion: 1.224.0\n",
            "wrong-version": b"Name: nautilus_trader\nVersion: 1.223.0\n",
            "duplicate-version": metadata.read_bytes() + b"Version: 1.224.0\n",
            "oversized": metadata.read_bytes() + b"\n" + b"x" * (2**20),
        }[fault])
    with pytest.raises(ValueError, match="^invalid native identity$"):
        identity()


@pytest.mark.parametrize("fault", [
    "missing", "version", "no-native", "wrong-loader", "wrong-spec", "shadow", "extra-path",
    "initializer", "modified-python", "modified-native", "loader-path", "missing-origin", "spec-path",
])
def test_native_identity_loaded_modules(native_install, monkeypatch, tmp_path, fault):
    identity, _, _ = native_install
    package = sys.modules["nautilus_trader"]
    model = sys.modules["nautilus_trader.model"]
    core = sys.modules["nautilus_trader.core"]
    if fault == "missing":
        monkeypatch.delitem(sys.modules, "nautilus_trader")
    elif fault == "version":
        package.__version__ = "SENSITIVE"
    elif fault == "no-native":
        monkeypatch.delitem(sys.modules, "nautilus_trader.core")
    elif fault == "wrong-loader":
        core.__spec__.loader = core.__loader__ = model.__loader__
    elif fault == "wrong-spec":
        model.__spec__.origin = core.__file__
    elif fault == "shadow":
        model.__spec__.origin = model.__file__ = str(tmp_path / "model.py")
    elif fault == "extra-path":
        package.__path__.append(str(tmp_path))
    elif fault == "spec-path":
        package.__spec__.submodule_search_locations = [str(tmp_path)]
    elif fault == "initializer":
        package.__spec__.origin = package.__file__ = model.__file__
    elif fault == "loader-path":
        model.__loader__.path = str(tmp_path / "shadow.py")
    elif fault == "missing-origin":
        del model.__file__
    else:
        path = Path(model.__file__ if fault == "modified-python" else core.__file__)
        path.write_bytes(b"x" * path.stat().st_size)
    with pytest.raises(ValueError, match="^invalid native identity$"):
        identity()


@pytest.mark.parametrize("fault", [
    "missing", "duplicate", "hash", "size", "empty", "noncanonical", "malformed", "traversal",
])
def test_native_identity_record(native_install, fault):
    identity, record, _ = native_install
    rows = record.read_text().splitlines()
    path, digest, size = rows[1].split(",")
    rows[1:2] = {
        "missing": [],
        "duplicate": [rows[1], rows[1]],
        "hash": [rows[1].replace("sha256=", "sha512=")],
        "size": [f"{path},{digest},{int(size) + 1}"],
        "empty": [f"{path},,"],
        "noncanonical": [f"{path},{digest},0{size}"],
        "malformed": ['"SENSITIVE'],
        "traversal": [rows[1], f"nautilus_trader/../{path},{digest},{size}"],
    }[fault]
    record.write_text("\n".join(rows) + "\n")
    with pytest.raises(ValueError, match="^invalid native identity$"):
        identity()


@pytest.mark.parametrize("target", ["METADATA", "RECORD", "model.py", "unloaded.py"])
def test_native_identity_never_reads_untrusted_files(native_install, tmp_path, monkeypatch, target):
    import io

    identity, record, _ = native_install
    package = record.parent.parent / "nautilus_trader"
    if target == "unloaded.py":
        row = record.read_text().splitlines()[1].replace("model.py", target)
        record.write_text(record.read_text() + row + "\n")
        (package / target).write_bytes(b"unused")
    path = (package if target.endswith(".py") else record.parent) / target
    outside = path.rename(tmp_path / target)
    path.symlink_to(outside)
    original_open = io.open

    def guarded_open(file, *args, **kwargs):
        assert file not in (path, outside), "unexpected file read"
        return original_open(file, *args, **kwargs)

    monkeypatch.setattr(io, "open", guarded_open)
    if target == "unloaded.py":
        assert identity()["file_count"] == 3
    else:
        with pytest.raises(ValueError, match="^invalid native identity$"):
            identity()


# The real Accounting module is read as syntax only. A disposable pytest
# project uses its reviewed names with inert bodies, never its implementations.
def test_accounting_report_pair(tmp_path):
    import ast
    import re
    import shlex

    import yaml

    path = "tests/accounting/test_release_lane.py"
    local = tmp_path / path
    local.parent.mkdir(parents=True)
    # This child must never inherit a parent repository's collection root.
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    shutil.copy("tests/accounting/conftest.py", local.parent)
    names = [n.name for n in ast.parse(Path(path).read_bytes()).body
             if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
    assert len(set(names)) == len(names) == 104
    local.write_text("".join(f"def {name}(): pass\n" for name in names))
    steps = yaml.load(Path(".github/workflows/ci.yml").read_bytes(), Loader=yaml.BaseLoader)
    runs = {s["name"]: s["run"] for s in steps["jobs"]["accounting-contract"]["steps"]
            if "run" in s and "name" in s}
    isolated = runs["Run isolated accounting fixture regressions"]
    seven = [s for s in isolated.split() if s.startswith(path + "::")]
    assert len(set(seven)) == len(seven) == 7
    focus = [path, "-k", "hard_do_not_create_registry or designated_reuse_seams_remain_canonical"]
    omit = ["--deselect=" + s for s in seven]
    # Check argument identities as text. Never execute shell or pass parsed
    # workflow options to pytest in the disposable project.
    def tokens(command):
        return shlex.split(command.replace("\\\n", " "))

    assert tokens(runs["Assert accounting source and schema reuse boundaries"]) == [
        "python", "-m", "pytest", "-q", *focus,
    ]
    assert tokens(isolated) == [
        "PYTHONDONTWRITEBYTECODE=1", "python3", "-m", "pytest", "-q", *seven,
    ]
    broad = runs["Run the accounting release lane"]
    roles = {
        "Assert accounting source and schema reuse boundaries": "reuse",
        "Run the accounting release lane": "phase1",
        "Run isolated accounting fixture regressions": "isolated",
        "Run the Phase 2 accounting release lane": "phase2",
    }
    assert [(s["name"], s.get("env", {}).get("NT_V4_LANE_STEP"))
            for s in steps["jobs"]["accounting-contract"]["steps"]
            if s.get("name") in roles or "NT_V4_LANE_STEP" in s.get("env", {})] == list(roles.items())
    phase2 = runs["Run the Phase 2 accounting release lane"]
    assert 'TMPDIR="$secure_tmp" ./scripts/test-accounting-release.sh phase2' in phase2.splitlines()
    assert re.findall(r'phase1_addopts\+=" (.*?)"', broad) == omit
    assert 'PYTEST_ADDOPTS="$phase1_addopts" ./scripts/test-accounting-release.sh phase1' in broad
    shell = Path("scripts/test-accounting-release.sh").read_text()
    assert "MANAGER_SDK_SCHEMA_TESTS=(\n  tests/accounting\n" in shell

    def child_targets(source, label):
        # Print-only summaries elsewhere in the script do not run a child.
        lines = source.replace("\\\n", " ").splitlines()
        calls = [tokens(s) for s in lines if s.lstrip().startswith(f"run_child {label} ")]
        assert len(calls) == 1
        assert calls[0][:6] == ["run_child", label, "python3", "-m", "pytest", "-q"]
        return calls[0][6:]

    assert child_targets(shell, "manager-sdk-schema") == ["${MANAGER_SDK_SCHEMA_TESTS[@]}"]
    for label in ("source-schema-reuse", "phase2-reuse-do-not-create"):
        assert child_targets(shell, label) == focus
    with pytest.raises(AssertionError):
        child_targets(shell.replace("run_child manager-sdk-schema ", "print_command "),
                      "manager-sdk-schema")
    env = dict(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONDONTWRITEBYTECODE="1",
               GITHUB_JOB="accounting-contract", GITHUB_EVENT_NAME="push", GITHUB_RUN_ID="17",
               GITHUB_RUN_ATTEMPT="2", GITHUB_SHA="c" * 40)

    def observe(step, args, expected=0, **overrides):
        run = subprocess.run(
            [sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q", *args],
            cwd=tmp_path, env={**env, "NT_V4_LANE_STEP": step, **overrides},
            text=True, capture_output=True, timeout=20,
        )
        assert run.returncode == expected, (run.stdout, run.stderr)
        return [s for s in run.stdout.splitlines() if s.startswith("NTV4_LANE ")]

    def reports(event):
        lines = []
        for step, args in (("reuse", focus), ("phase1", ["tests/accounting", *omit]),
                           ("phase1", [*focus, *omit]), ("isolated", seven), ("phase2", focus)):
            output = observe(step, args, GITHUB_EVENT_NAME=event)
            assert len(output) == 1
            lines.extend(output)
        return lines

    lines = reports("push")
    assert not observe("reuse", focus, GITHUB_JOB="other")
    assert not observe("unknown", focus)
    assert not observe("", focus)
    for key in ("GITHUB_RUN_ID", "GITHUB_SHA", "GITHUB_RUN_ATTEMPT", "GITHUB_EVENT_NAME"):
        assert not observe("reuse", focus, **{key: ""})

    def check(records, attempt="2", event="push", run="17", checkout="c" * 40):
        return subprocess.run(
            [sys.executable, "-I", "-B", "scripts/v4/accounting_lane_receipts.py",
             event, run, attempt, checkout],
            input="\n".join(records) + "\n", text=True, capture_output=True, timeout=10,
        )

    valid = check(lines)
    assert valid.returncode == 0, valid.stderr
    assert "104 distinct passes" in valid.stdout
    assert check(lines, attempt="3").returncode == 1
    assert check(lines, run="18").returncode == 1
    assert check(lines, checkout="d" * 40).returncode == 1
    # Replace only the seven deselections by the empty-set digest.
    forged = lines[1].rsplit(" ", 1)[0] + " " + lines[3].split()[-1]
    assert check([lines[0], forged, *lines[2:]]).returncode == 1
    pr = reports("pull_request")
    assert check(pr, event="pull_request").returncode == 0
    assert check(pr).returncode == 1
    assert check([*lines[:4], pr[4]]).returncode == 1
    other = [f"{path}::{name}" for name in names if f"{path}::{name}" not in seven]
    wrong = observe("isolated", seven[1:] + other[:1])
    assert len(wrong) == 1
    for changed in (
        [lines[4], *lines[1:4], lines[0]],
        lines[:-1], lines + lines[:1], lines[::-1], lines[:4] + lines[:1],
        lines[:3] + wrong + lines[4:], ["bad frame", *lines[1:]],
    ):
        invalid = check(changed)
        assert (invalid.returncode, invalid.stdout, invalid.stderr) == (
            1, "", "accounting: unmatched lane reports\n"
        )

    # Even a zero pytest exit is insufficient if a required report is
    # skipped, expected to fail, or never called.
    assert not observe("isolated", [*seven, "--collect-only"])
    base = local.read_text()
    selected = "def " + seven[0].split("::")[1] + "(): pass"
    assert base.count(selected) == 1
    for prelude, code in (
        ("@pytest.mark.skip", 0),
        ("@pytest.mark.xfail", 0),  # unexpected pass
        ("@pytest.mark.xfail(run=False)", 0),
        ("def setup_function(): assert False", 1),
        ("def teardown_function(): assert False", 1),
    ):
        local.write_text("import pytest\n" + base.replace(selected, prelude + "\n" + selected))
        assert not observe("isolated", seven, expected=code)

    # A broken third-party report should withhold evidence without
    # turning otherwise passing tests into a failing pytest job.
    local.write_text(base)
    (tmp_path / "conftest.py").write_text(
        "import pytest\n"
        "@pytest.hookimpl(tryfirst=True)\n"
        "def pytest_terminal_summary(terminalreporter):\n"
        "    terminalreporter.stats[''].append(type('Broken', (), {'nodeid': 1})())\n"
    )
    assert not observe("isolated", seven)
