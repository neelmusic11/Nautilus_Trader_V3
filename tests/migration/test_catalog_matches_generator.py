"""CI gate (M-3): committed catalog CSVs match the generator's output.

If a contributor edits ``generate_synthetic_catalog.py`` but forgets to
regenerate the committed CSVs (or the other way around), self-parity
results would silently drift across PRs. This test re-runs the generator
into a temporary directory and asserts bit-identical content with the
committed CSVs.
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import pandas as pd

_DATA_DIR = Path(__file__).resolve().parent / "data"
_GENERATOR = _DATA_DIR / "generate_synthetic_catalog.py"
_EXPECTED_CSVS = ("BTCUSDT-PERP_5m.csv", "ETHUSDT-PERP_5m.csv")


def test_committed_catalog_matches_generator(tmp_path: Path) -> None:
    """Regenerate into a tmpdir; assert frame-equal vs committed CSVs."""
    # Copy the generator into the tmpdir so it writes its output there
    # (the generator writes alongside itself via ``Path(__file__).parent``).
    tmp_generator = tmp_path / _GENERATOR.name
    tmp_generator.write_bytes(_GENERATOR.read_bytes())

    subprocess.run(
        [sys.executable, str(tmp_generator)],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )

    for name in _EXPECTED_CSVS:
        assert hashlib.sha256((_DATA_DIR / name).read_bytes()).digest() == hashlib.sha256(
            (tmp_path / name).read_bytes()
        ).digest(), f"catalog byte drift in {name}"
        committed = pd.read_csv(_DATA_DIR / name)
        regenerated = pd.read_csv(tmp_path / name)
        pd.testing.assert_frame_equal(
            committed,
            regenerated,
            check_exact=True,
            obj=f"catalog drift in {name}",
        )
