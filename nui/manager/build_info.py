"""Runtime build provenance helpers for the manager image."""
from __future__ import annotations

import os


def collect_build_info() -> dict[str, str]:
    """Return build metadata baked into the image environment."""
    return {
        "component": os.environ.get("NTV3_COMPONENT", "manager"),
        "image": os.environ.get("NTV3_IMAGE", "unknown"),
        "commit": os.environ.get("NTV3_BUILD_COMMIT", "unknown"),
        "branch": os.environ.get("NTV3_BUILD_BRANCH", "unknown"),
        "build_date": os.environ.get("NTV3_BUILD_DATE", "unknown"),
        "nt_core_build_mode": os.environ.get("NTV3_NT_CORE_BUILD_MODE", "unknown"),
    }
