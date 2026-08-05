"""A3.T5-β.1 finding #7 — manager image package-layout regression gates.

The NT-V3 manager image must preserve the ``nui/manager/...`` package
hierarchy at runtime so that imports of the form ``from nui.manager.X
import …`` (used by carved routers in the A3.T1.* PR stack) resolve.

Before β.1, the image:
  * Was built with context ``./nui``
  * COPY'd individual ``manager/X.py`` files into a flat ``/app/`` layout
  * Did NOT copy the ``manager/routers/`` directory at all (oversight)
  * Ran via ``python manager.py`` — top-level module, no parent package

That layout silently passed CI when manager.py was monolithic (relative
imports fell through to the bare fallback that hit /app/X.py directly).
The moment A3.T1.* shipped routers using full-package imports, the image
broke at boot — but the bug only surfaced on deploy, not at unit-test
time.

These tests are textual/structural over the four files β.1 touched.
They run without Docker, so they fire in every CI run. A separate
slow integration test (not included here) would build the image and
boot it; that's a follow-up for the CI runner config.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = REPO_ROOT / "nui" / "manager" / "Dockerfile"
COMPOSE = REPO_ROOT / "docker-compose.yml"
DOCKERIGNORE = REPO_ROOT / ".dockerignore"
MANAGER_PY = REPO_ROOT / "nui" / "manager" / "manager.py"


def test_dockerfile_copies_nui_package_tree():
    """The Dockerfile must COPY the full ``nui`` package (not per-file
    flat copies). The carved routers and any future submodule needs
    the directory hierarchy preserved."""
    text = DOCKERFILE.read_text()
    assert re.search(
        r"^COPY\s+nui\s+/app/nui\s*$", text, re.MULTILINE
    ), (
        "β.1 finding #7 broken — Dockerfile must contain `COPY nui /app/nui` "
        "(preserving the package hierarchy at runtime)"
    )


def test_dockerfile_does_not_use_flat_per_file_copy():
    """The pre-β.1 pattern of ``COPY manager/manager.py .`` is the
    canary that the flat layout has been reintroduced. Any per-file
    copy under /app/ root is a regression."""
    text = DOCKERFILE.read_text()
    # Tolerate the requirements.txt copy + static overlay (separate dst).
    bad_lines = [
        line for line in text.splitlines()
        if re.match(r"^COPY\s+manager/[^/\s]+\.py\s+\.\s*$", line)
    ]
    assert not bad_lines, (
        f"β.1 finding #7 regressed — Dockerfile has flat per-file COPY "
        f"lines that bypass the package layout: {bad_lines}"
    )


def test_dockerfile_cmd_uses_package_entrypoint():
    """``python manager.py`` (top-level) breaks `from .X` relative imports
    because there's no parent package. CMD must use ``python -m
    nui.manager.manager`` to run as the package module."""
    text = DOCKERFILE.read_text()
    assert re.search(
        r'CMD\s*\[\s*"python"\s*,\s*"-m"\s*,\s*"nui\.manager\.manager"\s*\]',
        text,
    ), (
        "β.1 finding #7 broken — Dockerfile CMD must run as "
        "`python -m nui.manager.manager` (package mode), not "
        "`python manager.py` (top-level mode)"
    )


def test_compose_manager_context_is_project_root():
    """The compose build context must be project root so the COPY in the
    Dockerfile can see the ``nui/`` tree. Pre-β.1 the context was
    ``./nui``, which precluded preserving the parent package name."""
    text = COMPOSE.read_text()
    # Find the manager service's build block.
    mgr_block = re.search(
        r"^\s*manager:\s*\n(?:.*\n)*?\s*build:\s*\n((?:\s+\S.*\n)+)",
        text,
        re.MULTILINE,
    )
    assert mgr_block, "manager service not found in docker-compose.yml"
    block = mgr_block.group(1)
    assert re.search(r"^\s*context:\s*\.\s*$", block, re.MULTILINE), (
        f"β.1 finding #7 broken — manager build context must be project "
        f"root (`.`), got block:\n{block}"
    )
    assert re.search(
        r"^\s*dockerfile:\s*nui/manager/Dockerfile\s*$", block, re.MULTILINE
    ), (
        f"β.1 finding #7 broken — when context is project root, "
        f"dockerfile path must be `nui/manager/Dockerfile`; got block:\n{block}"
    )


def test_compose_manager_mounts_core_log_sources_readonly():
    """The manager `/core_logs` endpoint resolves strategy-id → overlay stem
    from strategies.d/*.yml and then reads host logs/<stem>/nautilus.

    The manager container therefore needs read-only access to both trees; image
    bake-time copies are stale and cannot see runtime-created log files.
    """
    text = COMPOSE.read_text()
    mgr = re.search(
        r"^\s*manager:\s*\n(?P<body>.*?)(?=^\s{2}[a-zA-Z0-9_-]+:\s*$)",
        text,
        re.MULTILINE | re.DOTALL,
    )
    assert mgr, "manager service not found in docker-compose.yml"
    body = mgr.group("body")
    assert "- ./logs:/app/logs:ro" in body, (
        "manager must mount ./logs read-only at /app/logs so /core_logs can "
        "read Nautilus JSON files written by strategy containers"
    )
    assert "- ./strategies.d:/app/strategies.d:ro" in body, (
        "manager must mount ./strategies.d read-only at /app/strategies.d so "
        "/core_logs can map strategy_id labels to log overlay stems"
    )


def test_dockerignore_allows_nui_through():
    """The project-root .dockerignore is highly restrictive (``*`` then
    per-tree unignores). The manager image needs the ``nui/`` tree
    visible in its build context; the .dockerignore must un-ignore it."""
    text = DOCKERIGNORE.read_text()
    assert "!nui/" in text and "!nui/**" in text, (
        "β.1 finding #7 broken — .dockerignore must un-ignore `nui/` "
        "and `nui/**` so the manager build context can see the package"
    )


def test_manager_main_uses_package_uvicorn_target():
    """If ``__main__`` uses ``manager:app`` (top-level), uvicorn loads a
    SECOND module instance separate from the running ``nui.manager.manager``,
    silently breaking lifespan-assigned state. Must use the full package
    path."""
    text = MANAGER_PY.read_text()
    assert 'uvicorn.run("nui.manager.manager:app"' in text, (
        "β.1 finding #7 broken — manager.py __main__ must use "
        "`uvicorn.run(\"nui.manager.manager:app\", ...)` to match the "
        "package-mode CMD; using `\"manager:app\"` creates a second "
        "module instance with separate lifespan state"
    )
    # Defensive: the top-level `manager:app` form must NOT be present.
    assert 'uvicorn.run("manager:app"' not in text, (
        "β.1 finding #7 regressed — `uvicorn.run(\"manager:app\", ...)` "
        "found in manager.py; this is the pre-β.1 top-level form"
    )


def test_routers_directory_is_in_package_tree():
    """The whole point of finding #7 is that the carved routers — which
    live under nui/manager/routers/ — must be reachable in the image.
    Confirm the directory exists in the source tree (the Dockerfile's
    `COPY nui /app/nui` then carries it into the image)."""
    routers_dir = REPO_ROOT / "nui" / "manager" / "routers"
    assert routers_dir.is_dir(), (
        "nui/manager/routers/ does not exist in source tree — the carve "
        "stack hasn't landed on this branch yet OR the directory was "
        "deleted. Either way, the image-structure fix has nothing to "
        "carry into the image."
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
