"""Regression guard for the reboot behaviour around intentionally stopped members."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_live_strategy_restart_policy_preserves_intentional_stops_across_reboot():
    """The session recovery service may start the stack, but Docker must honour stops."""
    live_overlays = sorted((ROOT / "strategies.d").glob("*.yml"))

    assert live_overlays
    for overlay in live_overlays:
        assert "restart: unless-stopped" in overlay.read_text(encoding="utf-8"), overlay
