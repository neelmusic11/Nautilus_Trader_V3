"""
Portability regression — every component must build from any user's clone path.

Guards the user's "must work for any user on any machine" requirement.

Verifies on the live repo:
  - No V2 directory token in any committed non-test file
  - No absolute COPY/ADD source paths in any Dockerfile
  - Every compose build context is repo-relative
  - Every script passes `bash -n` syntax check
  - .env.example documents every operator-configurable env var
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
COMPOSE = REPO_ROOT / "docker-compose.yml"
ENV_EXAMPLE = REPO_ROOT / ".env.example"

# Files / dirs allowed to mention the V2 path. Docs/ is exempt because the
# 3.1.0 cutover-port-log and migration playbook intentionally reference V2
# locations as historical context — they're operator-facing audit trail, not
# shipped runtime code. MIGRATION/ + tests/ + nautilus_core/ are exempt for
# the same reason (audit, regression tests, vendored upstream).
V2_TOKEN = "/home/neelesh/Nautilus_Trader_V2"
ALLOWED_V2_TOKEN_DIRS = ("MIGRATION", "tests", "docs", ".git", "nautilus_core", "logs", ".backups")


def _iter_committed_files():
    out = subprocess.run(
        ["git", "ls-files"],
        cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=30,
    )
    assert out.returncode == 0, f"git ls-files failed: {out.stderr}"
    for rel in out.stdout.splitlines():
        if any(rel.startswith(d + "/") or rel == d for d in ALLOWED_V2_TOKEN_DIRS):
            continue
        yield REPO_ROOT / rel


def test_no_v2_path_token_in_committed_nontest_files():
    offenders: list[str] = []
    for path in _iter_committed_files():
        if not path.is_file():
            continue
        # Skip binary
        try:
            text = path.read_text()
        except (UnicodeDecodeError, IsADirectoryError):
            continue
        if V2_TOKEN in text:
            for lineno, line in enumerate(text.splitlines(), 1):
                if V2_TOKEN in line:
                    offenders.append(f"{path.relative_to(REPO_ROOT)}:{lineno}: {line.strip()[:100]}")
    assert not offenders, "V2 path token leaked into shipped files:\n" + "\n".join(offenders)


def test_dockerfiles_only_use_relative_copy_paths():
    """Every COPY/ADD source from the BUILD CONTEXT must be repo-relative.

    `COPY --from=<stage>` lines are skipped — those source paths live inside
    a prior build stage, not on the host filesystem, so absolute paths are
    standard and correct there.
    """
    offenders: list[str] = []
    for df in REPO_ROOT.rglob("Dockerfile*"):
        if any(part in (".git", "nautilus_core", ".backups") for part in df.parts):
            continue
        for lineno, line in enumerate(df.read_text().splitlines(), 1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if not re.match(r"^\s*(COPY|ADD)\b", stripped):
                continue
            # Skip multi-stage COPY (--from=<stage>): source is in the prior stage,
            # not on the host. Absolute paths are normal and correct there.
            if "--from=" in stripped:
                continue
            tokens = stripped.split()
            sources = [t for t in tokens[1:-1] if not t.startswith("--")]
            for src in sources:
                if src.startswith("/") or src.startswith(".."):
                    offenders.append(f"{df.relative_to(REPO_ROOT)}:{lineno}: {stripped[:100]}")
    assert not offenders, "non-relative COPY/ADD source(s):\n" + "\n".join(offenders)


def test_compose_build_contexts_are_relative():
    text = COMPOSE.read_text()
    offenders: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped.startswith("context:"):
            continue
        ctx = stripped.split(":", 1)[1].strip()
        if ctx.startswith("/") or ctx.startswith("~"):
            offenders.append(f"docker-compose.yml:{lineno}: {stripped}")
    assert not offenders, "absolute build context(s):\n" + "\n".join(offenders)


def test_all_shell_scripts_pass_syntax_check():
    """bash -n every committed shell script."""
    offenders: list[str] = []
    for sh in list(REPO_ROOT.glob("scripts/*.sh")) + list(REPO_ROOT.glob("installer/*.sh")):
        result = subprocess.run(
            ["bash", "-n", str(sh)],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode != 0:
            offenders.append(f"{sh.relative_to(REPO_ROOT)}: {result.stderr.strip()}")
    assert not offenders, "shell syntax errors:\n" + "\n".join(offenders)


def test_env_example_covers_operator_surface():
    """.env.example must document every env var the platform reads at runtime."""
    text = ENV_EXAMPLE.read_text()
    REQUIRED = (
        "NT_V3_MANAGER_PORT",
        "BINANCE_MODE",
        "STRATEGIES_DIR",
    )
    missing = [v for v in REQUIRED if v not in text]
    assert not missing, f".env.example missing required vars: {missing}"


def test_compose_config_resolves_from_any_cwd(tmp_path: Path):
    """`docker compose config` must work when run from a path outside the repo,
    using the repo's compose file via -f. This proves the file resolves
    independent of cwd (modulo the bind-mount sources, which are repo-relative
    in the compose itself)."""
    result = subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE), "config", "--quiet"],
        cwd=str(tmp_path),
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, (
        f"compose -f failed from {tmp_path}:\n{result.stdout}\n{result.stderr}"
    )
