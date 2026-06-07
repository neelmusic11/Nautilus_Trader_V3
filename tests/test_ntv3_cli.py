"""B.1.T2 — ntv3 CLI MVP tests.

Behavioural tests (per `feedback_test_gates_must_be_behavioral.md`):
every test drives the CLI either through `main(argv=[...])` or via
a subprocess and observes return code + emitted stdout/stderr +
scaffolded-file content. No substring-only gates.

Also exercises the operator-facing-message style rule (per
`feedback_operator_facing_message_style.md`): error and progress
messages must read as full sentences, no `[ntv3 strategy new]`-style
bracketed prefixes.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ntv3.cli import build_parser, main
from ntv3.strategy import new as strategy_new


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def fake_strategies_repo(tmp_path: Path) -> Path:
    """Build a minimal Nautilus_Strategies-shaped tree under tmp_path
    with a `strategies/demo_strategy/` template the CLI can scaffold from.

    Returns the repo root (the parent of the `strategies/` directory).
    """
    repo = tmp_path / "Nautilus_Strategies"
    strategies = repo / "strategies"
    demo = strategies / "demo_strategy"
    demo.mkdir(parents=True)

    # Minimal template content with every placeholder pattern the
    # substitution map handles. The CLI must rewrite each placeholder
    # in both filenames and content.
    (demo / "DemoStrategy_NT.py").write_text(
        '"""DemoStrategy_NT — demo template.\n\n'
        'This is the demo_strategy used by ntv3 strategy new.\n'
        '"""\n'
        'from __future__ import annotations\n\n'
        'class DemoStrategy:\n'
        '    name = "demo_strategy"\n'
        '    display = "DEMO"\n'
        '    nui_id = "demo"\n',
        encoding="utf-8",
    )
    (demo / "strategy_config.yaml").write_text(
        "# demo_strategy config\n"
        "nui_strategy_id: demo\n"
        "nui_display_name: DemoStrategy\n",
        encoding="utf-8",
    )
    (demo / "__init__.py").write_text("", encoding="utf-8")
    (demo / "README.md").write_text(
        "# demo_strategy\n\nClass: DemoStrategy. Slug: demo-strategy.\n",
        encoding="utf-8",
    )
    return repo


# ─────────────────────────────────────────────────────────────────────────────
# CLI top-level
# ─────────────────────────────────────────────────────────────────────────────

def test_cli_version_flag(capsys) -> None:
    """`ntv3 --version` exits 0 and prints the package version."""
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    captured = capsys.readouterr()
    assert re.search(r"ntv3 \d+\.\d+\.\d+", captured.out)


def test_cli_no_args_prints_help_exit_zero(capsys) -> None:
    """`ntv3` with no args prints the top-level help and returns 0
    (matching git's ergonomics)."""
    rc = main([])
    captured = capsys.readouterr()
    assert rc == 0
    assert "strategy" in captured.out


def test_cli_strategy_no_verb_prints_strategy_help(capsys) -> None:
    """`ntv3 strategy` with no verb prints the strategy-area help."""
    rc = main(["strategy"])
    captured = capsys.readouterr()
    assert rc == 0
    # The strategy subparser's help should mention each of the three verbs.
    for verb in ("new", "validate", "deploy"):
        assert verb in captured.out


def test_cli_unknown_subcommand_exits_nonzero(capsys) -> None:
    """`ntv3 strategy bogus` must NOT pretend to succeed."""
    with pytest.raises(SystemExit) as excinfo:
        main(["strategy", "bogus"])
    assert excinfo.value.code != 0


# ─────────────────────────────────────────────────────────────────────────────
# strategy new — happy path
# ─────────────────────────────────────────────────────────────────────────────

def test_strategy_new_scaffolds_directory(fake_strategies_repo: Path, capsys) -> None:
    """End-to-end happy path: scaffold a new strategy from the demo
    template; verify the destination directory exists, has the renamed
    files, and the content has every placeholder rewritten."""
    rc = main([
        "strategy", "new",
        "--template", "demo",
        "--alias", "my_alpha_v1",
        "--slot", "S99",
        "--strategies-repo", str(fake_strategies_repo),
    ])
    captured = capsys.readouterr()
    assert rc == 0, f"stderr: {captured.err}"

    dest = fake_strategies_repo / "strategies" / "S99" / "my_alpha_v1"
    assert dest.is_dir(), f"expected {dest} to exist"

    # The DemoStrategy_NT.py filename must be rewritten:
    py_file = dest / "MyAlphaV1_NT.py"
    assert py_file.is_file(), (
        f"expected {py_file} (renamed from DemoStrategy_NT.py); "
        f"got files: {sorted(p.name for p in dest.iterdir())}"
    )

    content = py_file.read_text(encoding="utf-8")
    # Every placeholder must be rewritten:
    assert "DemoStrategy" not in content
    assert "demo_strategy" not in content
    assert "MyAlphaV1" in content
    assert "my_alpha_v1" in content
    assert "MY_ALPHA_V1" in content


def test_strategy_new_renames_strategy_config_content(fake_strategies_repo: Path) -> None:
    """The strategy_config.yaml in the template uses lowercase 'demo'
    as the NUI id. Verify substitution rewrites it to the alias."""
    rc = main([
        "strategy", "new",
        "--alias", "my_alpha",
        "--strategies-repo", str(fake_strategies_repo),
    ])
    assert rc == 0

    cfg = (
        fake_strategies_repo / "strategies" / "S99" / "my_alpha" /
        "strategy_config.yaml"
    )
    assert cfg.is_file()
    text = cfg.read_text(encoding="utf-8")
    assert "nui_strategy_id: my_alpha" in text
    assert "nui_display_name: MyAlpha" in text


def test_strategy_new_dry_run_writes_nothing(fake_strategies_repo: Path, capsys) -> None:
    """--dry-run prints the plan but does NOT create the destination."""
    rc = main([
        "strategy", "new",
        "--alias", "ghost",
        "--slot", "S42",
        "--strategies-repo", str(fake_strategies_repo),
        "--dry-run",
    ])
    assert rc == 0
    captured = capsys.readouterr()
    assert "Dry-run mode" in captured.out

    dest = fake_strategies_repo / "strategies" / "S42" / "ghost"
    assert not dest.exists(), "dry-run must not create the destination directory"


def test_strategy_new_derives_slot_from_alias_prefix(fake_strategies_repo: Path) -> None:
    """Alias 's6_my_alpha' (starts with 's' + digits) should derive
    slot 'S6' automatically when --slot is not passed."""
    rc = main([
        "strategy", "new",
        "--alias", "s6_my_alpha",
        "--strategies-repo", str(fake_strategies_repo),
    ])
    assert rc == 0

    dest = fake_strategies_repo / "strategies" / "S6" / "s6_my_alpha"
    assert dest.is_dir()


def test_strategy_new_defaults_to_S99_when_alias_has_no_digit_prefix(fake_strategies_repo: Path) -> None:
    """Alias without a 's<n>' prefix falls back to slot S99."""
    rc = main([
        "strategy", "new",
        "--alias", "my_alpha",
        "--strategies-repo", str(fake_strategies_repo),
    ])
    assert rc == 0
    assert (fake_strategies_repo / "strategies" / "S99" / "my_alpha").is_dir()


# ─────────────────────────────────────────────────────────────────────────────
# strategy new — error paths
# ─────────────────────────────────────────────────────────────────────────────

def test_strategy_new_missing_alias_argparse_error(capsys) -> None:
    """--alias is required; argparse rejects the invocation."""
    with pytest.raises(SystemExit) as excinfo:
        main(["strategy", "new", "--template", "demo"])
    assert excinfo.value.code != 0


def test_strategy_new_destination_exists_loud_fails(fake_strategies_repo: Path, capsys) -> None:
    """Running scaffold twice with the same alias loud-fails on the
    second call rather than overwriting the existing directory."""
    rc1 = main([
        "strategy", "new",
        "--alias", "twin",
        "--strategies-repo", str(fake_strategies_repo),
    ])
    assert rc1 == 0
    rc2 = main([
        "strategy", "new",
        "--alias", "twin",
        "--strategies-repo", str(fake_strategies_repo),
    ])
    assert rc2 == 1, "second scaffold must refuse to overwrite"
    captured = capsys.readouterr()
    assert "already exists" in captured.err


def test_strategy_new_missing_repo_loud_fails(monkeypatch, capsys) -> None:
    """When the resolver cannot find a Nautilus_Strategies repo, the CLI
    must loud-fail with exit code 2 and an actionable stderr message.

    Deterministic across hosts: monkeypatches the resolver to return
    None (simulating the "no candidate path has a `strategies/`
    subdirectory" outcome) instead of relying on a non-existent path,
    which would still hit the canonical-path fallback on the operator's
    own host (where /home/neelesh/Nautilus_Strategies exists).

    Per `feedback_test_gates_must_be_behavioral.md`: an assertion of
    `rc in (0, 2)` would pass on any host regardless of whether the
    failure path actually fires — that's exactly the kind of "true on
    both sides" gate the memo warns against. This version exercises
    the failure path directly.
    """
    monkeypatch.setattr(
        strategy_new, "_resolve_strategies_repo", lambda _explicit: None,
    )
    rc = main([
        "strategy", "new",
        "--alias", "doomed",
    ])
    assert rc == 2, f"expected exit 2 when repo cannot be resolved; got {rc}"
    captured = capsys.readouterr()
    # Operator-friendly error: full sentence + actionable guidance, no
    # bracketed prefix (per feedback_operator_facing_message_style.md).
    assert "Nautilus_Strategies" in captured.err
    assert "--strategies-repo" in captured.err or "NTV3_STRATEGIES_REPO" in captured.err
    assert "[ntv3" not in captured.err


def test_strategy_new_empty_alias_after_normalize_loud_fails(fake_strategies_repo: Path, capsys) -> None:
    """An alias like '___' that normalizes to empty must loud-fail."""
    rc = main([
        "strategy", "new",
        "--alias", "___",
        "--strategies-repo", str(fake_strategies_repo),
    ])
    assert rc == 1
    captured = capsys.readouterr()
    assert "empty name" in captured.err.lower() or "normalize" in captured.err.lower()


# ─────────────────────────────────────────────────────────────────────────────
# Operator-facing message style (feedback_operator_facing_message_style.md)
# ─────────────────────────────────────────────────────────────────────────────

def test_no_bracketed_prefix_in_stderr_error_path(fake_strategies_repo: Path, capsys) -> None:
    """Error messages must NOT use bracketed prefixes like
    `[ntv3 strategy new]`. Per the feedback memo, errors are full
    sentences operator can act on.
    """
    rc = main([
        "strategy", "new",
        "--alias", "twin",
        "--strategies-repo", str(fake_strategies_repo),
    ])
    assert rc == 0
    rc2 = main([
        "strategy", "new",
        "--alias", "twin",
        "--strategies-repo", str(fake_strategies_repo),
    ])
    assert rc2 == 1
    captured = capsys.readouterr()
    assert "[ntv3" not in captured.err, (
        f"Error message must not contain bracketed [ntv3 ...] prefix; "
        f"got: {captured.err!r}"
    )


def test_no_bracketed_prefix_in_stdout_progress_path(fake_strategies_repo: Path, capsys) -> None:
    """Progress/info output also drops the bracketed prefix per the
    feedback memo. Verifies the success-path printer is operator-friendly."""
    rc = main([
        "strategy", "new",
        "--alias", "alpha",
        "--strategies-repo", str(fake_strategies_repo),
    ])
    assert rc == 0
    captured = capsys.readouterr()
    assert "[ntv3" not in captured.out, (
        f"Progress output must not contain bracketed [ntv3 ...] prefix; "
        f"got: {captured.out!r}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# strategy validate (implemented, B.1.T2.b) / deploy (stub)
# ─────────────────────────────────────────────────────────────────────────────

def test_strategy_validate_unknown_alias_exits_2(capsys) -> None:
    """validate now runs the 6 checks (B.1.T2.b). An unknown alias is a
    'could not run' condition → exit 2, with a plain-English message naming
    the known aliases and no bracketed jargon prefix. (Full behavioural
    coverage lives in tests/test_ntv3_cli_validate.py.)"""
    rc = main(["strategy", "validate", "my_alpha"])
    assert rc == 2
    captured = capsys.readouterr()
    assert "cannot validate" in captured.err.lower()
    assert "known aliases" in captured.err.lower()
    # Operator-facing: no bracketed prefix
    assert "[ntv3" not in captured.err


def test_strategy_deploy_unlocatable_config_exits_2(capsys) -> None:
    """deploy now generates an overlay (B.1.T2.c). With no locatable config for
    the alias it's a 'could not run' condition → exit 2, plain-English message,
    no bracketed jargon prefix. (Full behavioural coverage lives in
    tests/test_ntv3_cli_deploy.py.)"""
    rc = main(["strategy", "deploy", "my_alpha"])
    assert rc == 2
    captured = capsys.readouterr()
    assert "could not find a strategy_config.yaml" in captured.err.lower()
    assert "[ntv3" not in captured.err


# ─────────────────────────────────────────────────────────────────────────────
# Substitution helpers (unit-level)
# ─────────────────────────────────────────────────────────────────────────────

def test_normalize_alias_handles_mixed_case_and_specials() -> None:
    assert strategy_new._normalize_alias("My-Alpha v1!") == "my_alpha_v1"
    assert strategy_new._normalize_alias("S6") == "s6"
    assert strategy_new._normalize_alias("   already_clean   ") == "already_clean"
    assert strategy_new._normalize_alias("___") == ""


def test_to_camel_case_handles_snake() -> None:
    assert strategy_new._to_camel_case("my_alpha_v1") == "MyAlphaV1"
    assert strategy_new._to_camel_case("simple") == "Simple"
    assert strategy_new._to_camel_case("a_b_c") == "ABC"


def test_derive_slot_picks_s_prefix() -> None:
    assert strategy_new._derive_slot("s6_at_v11") == "S6"
    assert strategy_new._derive_slot("s11_ns4dca") == "S11"
    assert strategy_new._derive_slot("my_alpha_v1") == "S99"


def test_substitution_order_preserves_longer_patterns_first() -> None:
    """The substitution map must rewrite 'demo_strategy' BEFORE 'demo'
    so we don't end up with '<alias>_strategy' in the output."""
    subs = strategy_new._build_substitution_map("my_alpha")
    text = "demo_strategy and DemoStrategy and demo"
    out = strategy_new._apply_substitutions(text, subs)
    assert "my_alpha and MyAlpha and my_alpha" == out
    # Belt-and-suspenders: no remnant of 'demo' should remain.
    assert "demo" not in out


# ─────────────────────────────────────────────────────────────────────────────
# Subprocess smoke — module entry point
# ─────────────────────────────────────────────────────────────────────────────

def test_module_invocation_via_python_m_ntv3() -> None:
    """`python3 -m ntv3 --version` works as a subprocess. This is the
    documented invocation form in the README + every error message."""
    result = subprocess.run(
        [sys.executable, "-m", "ntv3", "--version"],
        capture_output=True, text=True, timeout=10,
        cwd=str(REPO_ROOT),
    )
    assert result.returncode == 0, f"stderr: {result.stderr}"
    assert re.search(r"ntv3 \d+\.\d+\.\d+", result.stdout)
