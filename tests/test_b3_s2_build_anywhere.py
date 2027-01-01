"""
B3 + S2 — Every build context is purely relative; fresh clone at any path
must produce all images.

Verifies:
  - ops/binance-data-updater/ exists and its root build context includes the
    shared ntv4 market-data package
  - runner/Dockerfile exists (S2)
  - All build contexts in docker-compose.yml use repo-relative paths
  - All strategy overlays reference the V3-named runner image
  - scripts/start.sh builds the runner image before bring-up
  - No /home/ references in any build context (data-updater, runner)
"""
from pathlib import Path
import subprocess


REPO_ROOT = Path(__file__).resolve().parent.parent
COMPOSE = REPO_ROOT / "docker-compose.yml"


# ──────────────────────────────────── B3 ────────────────────────────────────

def test_b3_data_updater_sources_present():
    d = REPO_ROOT / "ops" / "binance-data-updater"
    assert d.is_dir(), "ops/binance-data-updater/ missing"
    assert (d / "Dockerfile").exists()
    assert (d / "requirements.txt").exists()
    assert (d / "scripts").is_dir()
    for required in (
        "binance_fetcher.py", "fetch_data.py", "pg_sync.py",
        "fetch_daily_mcap.py", "fetch_daily_mcap_cg.py",
        "fetch_live_mcap_cmc.py", "import_mcap.py", "pg_backfill.py",
        "binance_data_refresh_loop.sh",
    ):
        assert (d / "scripts" / required).exists(), f"missing {required}"
    assert (REPO_ROOT / "ntv4" / "marketdata" / "binance_public.py").exists()


def test_b3_root_dockerignore_includes_only_updater_shared_ntv4_sources():
    patterns = (REPO_ROOT / ".dockerignore").read_text().splitlines()

    for required in (
        "!ops/binance-data-updater/",
        "!ops/binance-data-updater/**",
    ):
        assert required in patterns, f"root build context excludes {required}"

    ntv4_reincludes = [line for line in patterns if line.startswith("!ntv4")]
    assert ntv4_reincludes == [
        "!ntv4/",
        "!ntv4/__init__.py",
        "!ntv4/marketdata/",
        "!ntv4/marketdata/**",
    ]
    assert "!ntv4/**" not in patterns
    assert not any("validation" in pattern for pattern in ntv4_reincludes)


def test_b3_root_dockerignore_excludes_python_bytecode_from_every_context():
    patterns = (REPO_ROOT / ".dockerignore").read_text().splitlines()

    for excluded in (
        "**/__pycache__/",
        "**/__pycache__/**",
        "**/*.pyc",
        "**/*.pyo",
    ):
        assert excluded in patterns, f"root build context includes {excluded}"


def test_b3_dockerfile_uses_only_relative_paths():
    """No COPY/ADD instruction may reference paths outside the build context."""
    df = (REPO_ROOT / "ops" / "binance-data-updater" / "Dockerfile").read_text()
    for line in df.splitlines():
        if line.strip().startswith(("COPY ", "ADD ")):
            # Source must not start with / or ..
            parts = line.split()
            src = parts[1] if len(parts) >= 3 else ""
            assert not src.startswith("/"), f"absolute path in: {line}"
            assert not src.startswith(".."), f"escaping context: {line}"


def test_b3_dockerfile_copies_shared_client_from_root_context():
    text = (
        REPO_ROOT / "ops" / "binance-data-updater" / "Dockerfile"
    ).read_text()

    assert (
        "COPY ops/binance-data-updater/requirements.txt requirements.txt" in text
    )
    assert "COPY ops/binance-data-updater/scripts/ /app/scripts/" in text
    assert "COPY ntv4/__init__.py /app/ntv4/__init__.py" in text
    assert "COPY ntv4/marketdata/ /app/ntv4/marketdata/" in text
    assert "COPY ntv4/ /app/ntv4/" not in text
    assert "ntv4/validation" not in text
    assert "ENV PYTHONPATH=/app:/app/scripts" in text


def test_b3_requirements_no_redis():
    """Audit decision: Redis not ported (zero active consumers post Q1 2026)."""
    req = (REPO_ROOT / "ops" / "binance-data-updater" / "requirements.txt").read_text()
    for line in req.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            assert not line.lower().startswith("redis"), (
                f"Redis dep in requirements.txt — should be dropped per audit: {line}"
            )


def test_b3_compose_service_present():
    text = COMPOSE.read_text()
    assert "binance-data-updater:" in text, "binance-data-updater service missing from compose"
    assert "image: nt-v3-binance-data-updater:latest" in text


def test_b3_compose_build_context_is_relative():
    """Compose must expose ntv4 through a repo-root build context."""
    text = COMPOSE.read_text()
    expected = (
        "  binance-data-updater:\n"
        "    build:\n"
        "      context: .\n"
        "      dockerfile: ops/binance-data-updater/Dockerfile\n"
    )
    assert expected in text, (
        "binance-data-updater must build from the repo root with its explicit "
        "Dockerfile path"
    )


# ──────────────────────────────────── S2 ────────────────────────────────────

def test_s2_runner_dockerfile_exists():
    df = REPO_ROOT / "runner" / "Dockerfile"
    assert df.exists(), "runner/Dockerfile missing — required for fresh-clone build"
    wheel_df = REPO_ROOT / "runner" / "Dockerfile.ntcore-wheel"
    assert wheel_df.exists(), "runner/Dockerfile.ntcore-wheel missing — required for canonical NT core wheel builds"


def test_s2_runner_build_context_is_pruned():
    dockerignore = REPO_ROOT / ".dockerignore"
    assert dockerignore.exists(), ".dockerignore missing — local NT core builds should not ship the whole repo context"
    text = dockerignore.read_text()
    assert "!nautilus_core/**" in text
    assert "!runner/**" in text

    # Find positions: a global exclude (** or * or /* or /**) must appear BEFORE
    # the !runner/** and !nautilus_core/** re-includes, otherwise the re-includes
    # are no-ops and the entire repo gets shipped as build context.
    exclude_patterns = ("**", "*", "/*", "/**")
    exclude_idx = -1
    for line_no, line in enumerate(text.splitlines()):
        if line.strip() in exclude_patterns:
            exclude_idx = line_no
            break
    nautilus_idx = next(
        (i for i, line in enumerate(text.splitlines()) if "!nautilus_core/**" in line),
        -1,
    )
    runner_idx = next(
        (i for i, line in enumerate(text.splitlines()) if "!runner/**" in line),
        -1,
    )
    assert exclude_idx >= 0, ".dockerignore must have a global exclude (** or *)"
    assert nautilus_idx > exclude_idx, "!nautilus_core/** must come AFTER global exclude"
    assert runner_idx > exclude_idx, "!runner/** must come AFTER global exclude"


def test_s2_runner_dockerfile_uses_only_relative_paths():
    df = (REPO_ROOT / "runner" / "Dockerfile").read_text()
    for line in df.splitlines():
        if line.strip().startswith(("COPY ", "ADD ")):
            parts = line.split()
            src = parts[1] if len(parts) >= 3 else ""
            assert not src.startswith("/"), f"absolute path in: {line}"
            assert not src.startswith(".."), f"escaping context: {line}"


def test_s2_runner_no_v2_path_references():
    """Runner image source has zero V2 path references."""
    df = (REPO_ROOT / "runner" / "Dockerfile").read_text()
    assert "/home/neelesh" not in df
    assert "Nautilus_Trader_V2" not in df
    assert "nautilus_ui/sdk" not in df, (
        "Should reference V3 path nui/sdk, not V2 path nautilus_ui/sdk"
    )


def test_s2_overlays_use_v3_image_name():
    """Every strategies.d/*.yml must use the V3-named runner image.

    Skips on fresh clones where strategies.d/ contains only the README —
    overlays are operator-supplied and gitignored.
    """
    strat_d = REPO_ROOT / "strategies.d"
    overlays = list(strat_d.glob("*.yml"))
    if not overlays:
        import pytest
        pytest.skip("no strategies.d/*.yml overlays present (operator hasn't added any yet)")
    for f in overlays:
        text = f.read_text()
        assert "image: ${NT_V3_RUNNER_IMAGE:-nt-v3-nautilus-runner:latest}" in text, (
            f"{f.name} should use the NT_V3_RUNNER_IMAGE contract with a local default"
        )
        # Make sure the runner image contract is still the V3 runner
        for line in text.splitlines():
            if line.strip().startswith("image:"):
                assert "nt-v3-nautilus-runner" in line, f"{f.name}: stale image ref: {line}"


def test_s2_start_script_builds_runner_first():
    """start.sh must build the runner image before docker compose up."""
    import re
    s = (REPO_ROOT / "scripts" / "start.sh").read_text()
    build_idx = s.find("nt-v3-nautilus-runner:latest")
    # Match `docker compose ... up` (with optional intervening args like -f or "${ARR[@]}")
    compose_match = re.search(r"^\s*docker\s+compose\b[^\n]*\bup\b", s, flags=re.MULTILINE)
    assert build_idx >= 0, "scripts/start.sh must build nt-v3-nautilus-runner"
    assert compose_match is not None, "scripts/start.sh must invoke docker compose up"
    compose_idx = compose_match.start()
    assert build_idx < compose_idx, (
        "scripts/start.sh must build nt-v3-nautilus-runner BEFORE docker compose up — "
        "otherwise fresh clones can't start strategies"
    )


def test_s2_runner_defaults_to_local_nt_core_build():
    df = (REPO_ROOT / "runner" / "Dockerfile").read_text()
    assert "ARG NT_CORE_BUILD_MODE=local" in df
    assert "python -m venv /opt/ntv3-venv" in df
    local_stage = df.split("FROM nt-core-base AS nt-core-local", 1)[1].split(
        "FROM nt-core-base AS nt-core-release-wheel", 1
    )[0]
    assert "requirements-ntcore-build.lock" in local_stage
    assert "python -m pip install --no-cache-dir --require-hashes" in local_stage
    assert "python -m pip install --no-cache-dir --no-deps --no-build-isolation" in local_stage
    assert "/build/nautilus_core" in local_stage
    assert "python -m pip install --no-cache-dir --only-binary=:all: --require-hashes" in local_stage
    assert "requirements-runtime.lock" in local_stage
    assert "release-wheel" in df
    assert "nautilus_trader==1.224.0" in df


def test_s2_start_script_requires_explicit_vendor_opt_in():
    s = (REPO_ROOT / "scripts" / "start.sh").read_text()
    assert "NT_CORE_BUILD_MODE" in s
    assert "NTV3_ALLOW_VENDOR_NT_CORE" in s


# ──────────────────────────── Build-from-anywhere ───────────────────────────

def test_compose_no_absolute_paths_in_build_contexts():
    """Sanity: no build: context: under services may use absolute paths."""
    text = COMPOSE.read_text()
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("context:"):
            ctx = stripped.split(":", 1)[1].strip()
            assert not ctx.startswith("/"), (
                f"compose build context is absolute (breaks portability): {line}"
            )


def test_compose_config_resolves_at_repo_root():
    """`docker compose config` must succeed from repo root with no shell tricks."""
    result = subprocess.run(
        ["docker", "compose", "config", "--quiet"],
        cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, (
        f"compose config failed:\n{result.stdout}\n{result.stderr}"
    )
