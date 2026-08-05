from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest


def test_nautilus_core_json_log_size_rotation_and_retention(tmp_path: Path) -> None:
    """Exercise Nautilus' Rust logger rotation without touching live containers."""
    pytest.importorskip("nautilus_trader")

    script = textwrap.dedent(
        """
        import gc
        import json
        import sys
        import time
        from pathlib import Path

        from nautilus_trader.common.component import init_logging, Logger
        from nautilus_trader.common.enums import LogLevel
        from nautilus_trader.model.identifiers import TraderId

        log_dir = Path(sys.argv[1])
        guard = init_logging(
            trader_id=TraderId("NTV3-ROTATION-PROBE"),
            level_stdout=LogLevel.OFF,
            level_file=LogLevel.DEBUG,
            directory=str(log_dir),
            file_name="rotation-probe",
            file_format="json",
            component_levels={"RotationProbe": "DEBUG"},
            colors=False,
            max_file_size=2048,
            max_backup_count=2,
        )
        logger = Logger("RotationProbe")
        for i in range(100):
            logger.debug("rotation_probe_event index=%04d payload=%s" % (i, "x" * 180))

        del logger
        del guard
        gc.collect()
        time.sleep(0.2)

        files = sorted(log_dir.iterdir(), key=lambda p: p.name)
        summary = {
            "count": len(files),
            "names": [p.name for p in files],
            "suffixes": sorted({p.suffix for p in files}),
            "sizes": [p.stat().st_size for p in files],
            "first_lines": [p.read_text(encoding="utf-8").splitlines()[0] for p in files],
        }
        print("SUMMARY=" + json.dumps(summary, sort_keys=True))
        """
    )

    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        check=True,
        text=True,
        capture_output=True,
    )
    summary_line = next(
        line for line in result.stdout.splitlines() if line.startswith("SUMMARY=")
    )
    summary = json.loads(summary_line.removeprefix("SUMMARY="))

    assert 2 <= summary["count"] <= 3
    assert summary["suffixes"] == [".json"]
    assert all(name.startswith("rotation-probe_") for name in summary["names"])
    assert all(size > 0 for size in summary["sizes"])
    for line in summary["first_lines"]:
        row = json.loads(line)
        assert row["component"] == "RotationProbe"
        assert row["level"] == "DEBUG"
