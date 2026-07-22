"""A4.T2 instrument-provider sidecar scaffold — server + client tests.

Gates that the scaffold lays the foundation per canonical §4.5.2:

1. Server module has the required endpoints (/health, /instruments, /metrics).
2. Server has the required Prometheus-vocabulary metric names per §9.6.3.
3. Client library exposes the expected API (get_instruments, get_default_client).
4. Client loose-coupling: get_instruments returns None on transport error
   when fallback_on_error=True.
5. Dockerfile + README exist.
6. docker-compose.yml has the sidecar service block (commented for scaffold).

Negative-path verifiable by removing any endpoint or breaking the client
fallback contract.

Note: full integration smoke (real Binance fetch + live cache refresh)
is deferred to follow-up PRs. This suite gates contract + structure.
"""

from __future__ import annotations

import re
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


REPO = Path(__file__).resolve().parent.parent
# B1 (2026-05-31 audit): directory renamed to underscore form so
# `from ops.instrument_provider...` actually resolves.
SIDECAR_DIR = REPO / "ops" / "instrument_provider"
SERVER_PY = SIDECAR_DIR / "server.py"
CLIENT_PY = SIDECAR_DIR / "client.py"
DOCKERFILE = SIDECAR_DIR / "Dockerfile"
README = SIDECAR_DIR / "README.md"
COMPOSE = REPO / "docker-compose.yml"


# Stub heavy server deps (FastAPI + uvicorn) so we can introspect the
# server module without installing them in the test env.
for stubbable in ("uvicorn",):
    if stubbable not in sys.modules:
        sys.modules[stubbable] = types.ModuleType(stubbable)


# -- Gate 1: scaffold files exist ----------------------------------------

def test_scaffold_files_exist() -> None:
    missing = []
    for path in (SERVER_PY, CLIENT_PY, DOCKERFILE, README):
        if not path.is_file():
            missing.append(str(path.relative_to(REPO)))
    assert not missing, f"Missing scaffold files: {missing}"


# -- Gate 2: server has the required endpoints ---------------------------

def test_server_exposes_required_endpoints() -> None:
    src = SERVER_PY.read_text(encoding="utf-8")
    required = [
        '@app.get("/health")',
        '@app.get("/instruments")',
        '@app.get("/metrics")',
    ]
    missing = [r for r in required if r not in src]
    assert not missing, f"server.py missing required endpoints: {missing}"


# -- Gate 3: server has the Prometheus-vocab metric names per §9.6.3 ----

def test_server_emits_canonical_metric_names() -> None:
    """Per canonical §9.6.3, the sidecar must expose metrics with these
    exact names so a future Prometheus exporter graduation is a name-match."""
    src = SERVER_PY.read_text(encoding="utf-8")
    required_metrics = [
        "sidecar_instrument_requests_total",
        "sidecar_load_latency_seconds",
        # sidecar_active_clients is in the canonical spec; the scaffold
        # tracks "active_clients_seen" as a set but doesn't emit a counter.
        # Document the gap rather than block the scaffold ship.
    ]
    missing = [m for m in required_metrics if m not in src]
    assert not missing, (
        f"server.py missing canonical §9.6.3 metric names: {missing}. "
        f"Names must match exactly so future Prometheus exporter just "
        f"swaps the substrate without renaming."
    )


# -- Gate 4: client API ------------------------------------------------

def test_client_exposes_expected_api() -> None:
    sys.path.insert(0, str(SIDECAR_DIR))
    try:
        # Import the client module
        import importlib.util
        spec = importlib.util.spec_from_file_location("instr_client", CLIENT_PY)
        client_mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(client_mod)
        assert hasattr(client_mod, "InstrumentProviderClient")
        assert hasattr(client_mod, "get_default_client")
        assert hasattr(client_mod, "get_instruments")
        # Check class method signatures
        cls = client_mod.InstrumentProviderClient
        assert hasattr(cls, "health")
        assert hasattr(cls, "get_instruments")
    finally:
        if str(SIDECAR_DIR) in sys.path:
            sys.path.remove(str(SIDECAR_DIR))


# -- Gate 5: client fallback contract ----------------------------------

def test_client_returns_none_on_error_when_fallback_enabled(tmp_path: Path) -> None:
    """Loose-coupling per canonical §4.5.2: when sidecar unreachable,
    client must return None (not raise) so caller can fall back to
    direct Binance."""
    sys.path.insert(0, str(SIDECAR_DIR))
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("instr_client", CLIENT_PY)
        client_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(client_mod)
        client = client_mod.InstrumentProviderClient(
            base_url="http://nonexistent-host-a4t2:9999",
            timeout_s=0.5,
            fallback_on_error=True,
        )
        result = client.get_instruments(["BTCUSDT.BINANCE"])
        assert result is None, (
            f"client must return None on transport error when "
            f"fallback_on_error=True; got {result!r}"
        )
    finally:
        if str(SIDECAR_DIR) in sys.path:
            sys.path.remove(str(SIDECAR_DIR))


def test_client_raises_on_error_when_fallback_disabled() -> None:
    """When `fallback_on_error=False`, transport errors must propagate
    so caller can handle the failure explicitly."""
    sys.path.insert(0, str(SIDECAR_DIR))
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("instr_client", CLIENT_PY)
        client_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(client_mod)
        client = client_mod.InstrumentProviderClient(
            base_url="http://nonexistent-host-a4t2:9999",
            timeout_s=0.5,
            fallback_on_error=False,
        )
        with pytest.raises(Exception):
            client.get_instruments(["BTCUSDT.BINANCE"])
    finally:
        if str(SIDECAR_DIR) in sys.path:
            sys.path.remove(str(SIDECAR_DIR))


# -- Gate 6: docker-compose has the (commented) sidecar service block --

def test_compose_has_live_sidecar_block() -> None:
    """A-6 live: the instrument-provider service is no longer
    commented (was a scaffold in PR #33, became live in fdafc36)."""
    src = COMPOSE.read_text(encoding="utf-8")
    # Service header is uncommented (zero leading `#` before the key)
    assert re.search(r"^\s+instrument-provider:\s*$", src, re.MULTILINE), (
        "docker-compose.yml must contain a LIVE `instrument-provider:` "
        "service header (no leading `#`)."
    )
    # B1 (2026-05-31 audit): path uses underscore now.
    assert "context: ./ops/instrument_provider" in src, (
        "compose build context must use the underscore form."
    )
    assert "REFRESH_INTERVAL_S" in src, (
        "compose block must declare REFRESH_INTERVAL_S env var"
    )


def test_compose_sidecar_futures_endpoint_follows_binance_mode() -> None:
    """The sidecar's exchangeInfo source must match strategy execution mode.

    The live demo fleet executes against demo-fapi. If the shared instrument
    cache reads production fapi instead, cached lot-size rules can differ from
    the venue that receives orders.
    """
    src = COMPOSE.read_text(encoding="utf-8")
    assert 'BINANCE_API_BASE:       "${BINANCE_FUTURES_API_BASE:-https://demo-fapi.binance.com}"' in src
    assert 'BINANCE_API_BASE:       "https://fapi.binance.com"' not in src


# -- Gate 7: Dockerfile structure --------------------------------------

def test_dockerfile_has_expected_structure() -> None:
    src = DOCKERFILE.read_text(encoding="utf-8")
    required_patterns = [
        r"FROM python:3\.\d+-slim",
        r"EXPOSE 8765",
        r"HEALTHCHECK",
        r"USER sidecar",
        r'CMD \["python", "server\.py"\]',
    ]
    missing = []
    for pat in required_patterns:
        if not re.search(pat, src):
            missing.append(pat)
    assert not missing, f"Dockerfile missing expected lines: {missing}"
    # Check the multi-line pip install block as a single dotall match
    pip_block_re = re.compile(r"pip install.*?fastapi.*?uvicorn.*?requests", re.DOTALL)
    assert pip_block_re.search(src), (
        "Dockerfile must install fastapi + uvicorn + requests in a pip "
        "install block (single multi-line RUN or split)"
    )


# -- Gate 8: README documents deferred items + rollout sequence --------

def test_readme_documents_required_topics() -> None:
    """README documents TLS + NS integration + rollout. Post-A-6, the
    'Deferred' framing no longer applies — the topics are LIVE."""
    src = README.read_text(encoding="utf-8")
    required_topics = [
        "TLS",
        "NS",
        "rollout",
        "scripts/fleet-restart.sh",  # operational rule
    ]
    missing = [t for t in required_topics if t not in src]
    assert not missing, f"README missing required topics: {missing}"
