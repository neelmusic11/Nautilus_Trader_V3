"""Exercise the CI gate in disposable repositories with real pytest sessions."""

import json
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
PASS = "def test_ok(): pass\n"


@pytest.fixture
def repo(tmp_path):
    inventory = {
        "foundation": {FIRST: ["test_ok"], SECOND: ["test_case"]},
        "migration": {OTHER: ["test_other"]},
    }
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


@pytest.mark.parametrize("args", [("unknown",), ("foundation", "--collect-only")])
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
