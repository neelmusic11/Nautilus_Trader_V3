"""A4.T4 regression gates — overlay-args helper extraction (AUD-038).

AUD-038 flagged four shell scripts that duplicated the
`strategies.d/*.yml` glob loop:

    shopt -s nullglob
    for f in strategies.d/*.yml; do
        COMPOSE_ARGS+=(-f "$f")
    done
    shopt -u nullglob

A4.T4 extracted the loop into `scripts/lib/_overlay_args.sh::collect_overlay_args`
and `collect_overlay_names`. These tests gate that:

  * the helper file exists and exposes the two functions,
  * each of the four caller scripts sources the helper,
  * none of the four caller scripts still inlines the loop body,
  * the helper invocation runs end-to-end on the local repo and produces
    the expected `-f path` pair count.

Source-grep / regex assertions over canonical files plus a subprocess
smoke against the helper. No docker / compose / PG involvement.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HELPER = REPO_ROOT / "scripts" / "lib" / "_overlay_args.sh"
CALLER_SCRIPTS = [
    REPO_ROOT / "scripts" / "start.sh",
    REPO_ROOT / "scripts" / "stop.sh",
    REPO_ROOT / "scripts" / "emergency-restart.sh",
    REPO_ROOT / "scripts" / "restore.sh",
]


def _read(p: Path) -> str:
    return p.read_text()


# ─────────────────────────────────────────────────────────────────────────────
# Helper file exists and exposes both functions
# ─────────────────────────────────────────────────────────────────────────────

def test_helper_file_exists():
    assert HELPER.is_file(), (
        f"A4.T4 helper missing at {HELPER}. AUD-038: overlay-args glob "
        "must live in scripts/lib/_overlay_args.sh as the single source "
        "of truth."
    )


def test_helper_exposes_collect_overlay_args():
    text = _read(HELPER)
    assert re.search(
        r"^collect_overlay_args\s*\(\)\s*\{", text, re.MULTILINE
    ), (
        "scripts/lib/_overlay_args.sh must expose "
        "`collect_overlay_args()` — the function callers invoke to build "
        "their COMPOSE_ARGS array."
    )


def test_helper_exposes_collect_overlay_names():
    text = _read(HELPER)
    assert re.search(
        r"^collect_overlay_names\s*\(\)\s*\{", text, re.MULTILINE
    ), (
        "scripts/lib/_overlay_args.sh must expose "
        "`collect_overlay_names()` — used by start.sh for the operator "
        "log line listing overlay basenames."
    )


def test_helper_filters_example_files():
    """Defensive filter for *.example so a stray `*.yml.example` rename
    doesn't slip into the compose-args set."""
    text = _read(HELPER)
    assert "*.example" in text, (
        "Helper should filter *.example overlays. preflight.sh already "
        "excludes them via `find … -not -name '*.example'`; the helper "
        "should match for consistency."
    )


# ─────────────────────────────────────────────────────────────────────────────
# Each caller script sources the helper
# ─────────────────────────────────────────────────────────────────────────────

def test_all_caller_scripts_source_the_helper():
    """Every caller script must `source` the helper. Without the source,
    the function call would raise `command not found` at runtime."""
    missing = []
    for script in CALLER_SCRIPTS:
        text = _read(script)
        if not re.search(
            r"source\s+\"?\$\{?REPO_ROOT\}?/scripts/lib/_overlay_args\.sh\"?",
            text,
        ):
            missing.append(str(script.relative_to(REPO_ROOT)))
    assert not missing, (
        "These caller scripts no longer source the A4.T4 overlay helper: "
        f"{missing}. Add: source \"$REPO_ROOT/scripts/lib/_overlay_args.sh\""
    )


def test_all_caller_scripts_invoke_collect_overlay_args():
    """Every caller script must invoke `collect_overlay_args COMPOSE_ARGS`
    (or some named array). Bare `source` without the call gets us
    nothing."""
    missing = []
    for script in CALLER_SCRIPTS:
        text = _read(script)
        if not re.search(r"\bcollect_overlay_args\s+\w+", text):
            missing.append(str(script.relative_to(REPO_ROOT)))
    assert not missing, (
        "These caller scripts source the helper but never invoke "
        f"collect_overlay_args: {missing}. Sourcing alone has no effect."
    )


# ─────────────────────────────────────────────────────────────────────────────
# No caller script still inlines the loop body
# ─────────────────────────────────────────────────────────────────────────────

_INLINE_LOOP_PATTERN = re.compile(
    r"for\s+\w+\s+in\s+strategies\.d/\*\.yml",
)


def test_no_caller_inlines_the_overlay_loop():
    """The whole point of A4.T4 is removing the duplicated loop.
    Any caller that still inlines it has regressed the refactor."""
    offenders = []
    for script in CALLER_SCRIPTS:
        text = _read(script)
        if _INLINE_LOOP_PATTERN.search(text):
            offenders.append(str(script.relative_to(REPO_ROOT)))
    assert not offenders, (
        f"These caller scripts still inline `for f in strategies.d/*.yml`: "
        f"{offenders}. Replace with: collect_overlay_args COMPOSE_ARGS"
    )


def test_only_helper_owns_the_overlay_glob():
    """Cross-check: the ONLY file under scripts/ that should contain the
    glob `strategies.d/*.yml` inside a for-loop is the helper itself.
    Any other hit means someone bypassed the helper."""
    offenders = []
    for path in (REPO_ROOT / "scripts").rglob("*.sh"):
        if path == HELPER:
            continue
        try:
            text = path.read_text()
        except (OSError, UnicodeDecodeError):
            continue
        if _INLINE_LOOP_PATTERN.search(text):
            offenders.append(str(path.relative_to(REPO_ROOT)))
    assert not offenders, (
        f"Files outside the helper still inline the overlay glob: "
        f"{offenders}. Route them through collect_overlay_args."
    )


# ─────────────────────────────────────────────────────────────────────────────
# End-to-end smoke: source the helper, build args, count them
# ─────────────────────────────────────────────────────────────────────────────

def test_helper_end_to_end_builds_compose_args():
    """Source the helper in a fresh bash subprocess, build COMPOSE_ARGS,
    print the count + path list. Verify each overlay in strategies.d/ is
    represented exactly once and that *.example overlays are filtered."""
    script = (
        f"set -euo pipefail\n"
        f"cd {REPO_ROOT}\n"
        f"source {HELPER}\n"
        f"COMPOSE_ARGS=(-f docker-compose.yml)\n"
        f"collect_overlay_args COMPOSE_ARGS\n"
        f"echo COUNT:${{#COMPOSE_ARGS[@]}}\n"
        f'for a in "${{COMPOSE_ARGS[@]}}"; do echo ARG:$a; done\n'
    )
    result = subprocess.run(
        ["bash", "-c", script],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, (
        f"Helper smoke failed (rc={result.returncode}): {result.stderr}"
    )
    lines = result.stdout.splitlines()
    count_line = next((l for l in lines if l.startswith("COUNT:")), None)
    assert count_line, f"COUNT: line missing in helper smoke output:\n{result.stdout}"

    overlay_files = sorted(
        p for p in (REPO_ROOT / "strategies.d").glob("*.yml")
        if not p.name.endswith(".example")
    )
    # COMPOSE_ARGS starts seeded with (-f docker-compose.yml) = 2 args,
    # then 2 args (-f path) per overlay. Total = 2 + 2*N.
    expected_count = 2 + 2 * len(overlay_files)
    actual_count = int(count_line.split(":", 1)[1])
    assert actual_count == expected_count, (
        f"Helper produced {actual_count} args; expected {expected_count} "
        f"(2 base + 2 per overlay × {len(overlay_files)} overlays)."
    )

    args = [l[len("ARG:"):] for l in lines if l.startswith("ARG:")]
    expected_paths = {f"strategies.d/{p.name}" for p in overlay_files}
    actual_paths = {a for a in args if a.startswith("strategies.d/")}
    assert actual_paths == expected_paths, (
        f"Overlay path set mismatch.\n"
        f"  missing: {expected_paths - actual_paths}\n"
        f"  extra:   {actual_paths - expected_paths}"
    )
