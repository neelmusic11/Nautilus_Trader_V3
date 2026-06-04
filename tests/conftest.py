"""
Shared pytest configuration.
"""
import os
import sys

_THIS_DIR = os.path.dirname(__file__)

# Ensure nui.sdk is importable
sys.path.insert(0, os.path.join(_THIS_DIR, "..", "nui", "sdk"))
sys.path.insert(0, os.path.join(_THIS_DIR, ".."))

# B1.T4: NS strategies cross-repo import for tests/migration/. Per locked
# decision D7 in project_b1_t4_handover.md — the demo parity strategy and
# every per-strategy parity test imports `shared.*` from the NS repo.
# Resolved by NT_V3_NS_STRATEGIES_DIR env var first, then by relative path
# from this repo's working tree. The migration suite verifies the path
# exists at collection time (see tests/migration/conftest.py).
_NS_STRATEGIES_DIR = os.environ.get(
    "NT_V3_NS_STRATEGIES_DIR",
    os.path.abspath(
        os.path.join(_THIS_DIR, "..", "..", "Nautilus_Strategies", "strategies"),
    ),
)
if os.path.isdir(_NS_STRATEGIES_DIR) and _NS_STRATEGIES_DIR not in sys.path:
    sys.path.insert(0, _NS_STRATEGIES_DIR)
