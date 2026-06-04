"""Collection-time + session-time guards for the parity-harness migration suite.

Two guards, both scoped to the migration suite (this conftest is only
loaded by pytest when the ``tests/migration/`` directory is part of the
collection tree, so the guards never fire on unrelated runs like
``pytest tests/test_yaml_from_dataclass.py``):

  1. NS strategies cross-repo import directory must exist (per locked
     decision D7). Surfaced as ``pytest.UsageError`` from a session-scoped
     autouse fixture so the failure is the first thing the user sees,
     not a cascade of ``ModuleNotFoundError`` from each test.

  2. Synthetic catalog CSVs must be present + healthy
     (``tests/migration/data/``). If a CSV is missing OR truncated, the
     fixture regenerates ALL of them via the deterministic generator.
     A truncated file (file size 0 or fewer than 100 lines) is treated
     as corrupt and overwritten.

Both guards skip silently when running under a pytest-xdist worker that
isn't the master — the master worker handles the regen; replicas just
read.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_THIS_DIR = Path(__file__).resolve().parent
_DATA_DIR = _THIS_DIR / "data"
_GENERATOR = _DATA_DIR / "generate_synthetic_catalog.py"
_EXPECTED_CSVS = ("BTCUSDT-PERP_5m.csv", "ETHUSDT-PERP_5m.csv")
# Minimum sensible row count for a 3-day × 5m × 1-symbol CSV; the real
# value is 864 + 1 header. Anything < 100 lines is treated as corrupt.
# This threshold targets the synthetic catalog ONLY — per-strategy 30d
# catalogs (B.2 / B.3 / D.0.2) have their own row count (≈ 8641 for 30d
# × 5m × 1 symbol) and are loaded directly via the harness's _load_csv
# validation (file-exists + non-empty + no NaN + monotonic ts).
_MIN_CSV_LINES = 100
_NS_STRATEGIES_DIR = os.environ.get(
    "NT_V3_NS_STRATEGIES_DIR",
    str((_THIS_DIR / ".." / ".." / ".." / "Nautilus_Strategies" / "strategies").resolve()),
)


def _is_xdist_replica() -> bool:
    """True iff running under pytest-xdist on a non-leader worker.

    pytest-xdist sets ``PYTEST_XDIST_WORKER`` on each worker (typically
    ``gw0``, ``gw1``, ...). The master process does NOT set it. To avoid
    every worker re-running the catalog regen, the leader (smallest
    numeric suffix on ``gw*``, or any worker named "master") performs
    the preflight + regen; all others skip. The regen writes
    deterministic bytes so a stray race-window double-write is
    self-healing, but skipping is cheaper than racing.
    """
    worker_id = os.environ.get("PYTEST_XDIST_WORKER")
    if worker_id is None:
        return False  # single-process or master — do the preflight
    if worker_id in ("master", "gw0"):
        return False
    return True


def _csv_health(path: Path) -> str:
    """Returns 'ok' / 'missing' / 'corrupt' for the catalog CSV at ``path``."""
    if not path.exists():
        return "missing"
    if path.stat().st_size == 0:
        return "corrupt"
    # Cheap line-count without loading pandas — count newline bytes.
    with path.open("rb") as fh:
        line_count = sum(1 for _ in fh)
    if line_count < _MIN_CSV_LINES:
        return "corrupt"
    return "ok"


def _run_generator() -> None:
    """Invoke the deterministic catalog generator, capturing stderr."""
    result = subprocess.run(
        [sys.executable, str(_GENERATOR)],
        cwd=_DATA_DIR,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise pytest.UsageError(
            "Synthetic catalog regeneration failed. Run the generator "
            f"manually to diagnose: `python {_GENERATOR}`. "
            f"Subprocess returncode={result.returncode}. "
            f"stderr:\n{result.stderr.strip()}\n"
            f"stdout:\n{result.stdout.strip()}",
        )


@pytest.fixture(scope="session", autouse=True)
def _migration_suite_preflight() -> None:
    """Single session-scoped preflight for the migration suite.

    Bundles the NS-dir + catalog-health checks so the failure modes are
    a single readable diagnostic at session start, not a cascade per test.
    """
    if _is_xdist_replica():
        # The master worker handled regen; replicas just read.
        return

    if not os.path.isdir(_NS_STRATEGIES_DIR):
        raise pytest.UsageError(
            "The parity-harness migration suite requires the sibling "
            "Nautilus_Strategies repo to be checked out alongside NT-V3. "
            f"Looked for: {_NS_STRATEGIES_DIR}. "
            "Either clone Nautilus_Strategies as a sibling directory "
            "(`git clone https://github.com/neelmusic11/Nautilus_Strategies.git`), "
            "set NT_V3_NS_STRATEGIES_DIR to the strategies directory, "
            "or run pytest with `--ignore=tests/migration` to skip this suite.",
        )

    health = {name: _csv_health(_DATA_DIR / name) for name in _EXPECTED_CSVS}
    bad = {name: state for name, state in health.items() if state != "ok"}
    if not bad:
        return

    if not _GENERATOR.exists():
        raise pytest.UsageError(
            f"Synthetic catalog files are {bad} but the generator script "
            f"is missing at {_GENERATOR}. Either restore the catalog "
            "files from git, or check that the tests/migration/data/ "
            "exception in .gitignore is intact.",
        )

    _run_generator()
