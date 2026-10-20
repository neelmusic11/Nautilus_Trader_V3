from __future__ import annotations

import json
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[2]
MANAGER = ROOT / "nui/manager"
sys.path.insert(0, str(ROOT))

from nui.manager.ui_assets import _get_dashboard_html  # noqa: E402


STATE = {"command": None, "version": 3}

SUMMARY = {
    "repair_id": 42,
    "candidate_version": 3,
    "manager_strategy_id": "s6-at-v11",
    "nt_strategy_id": "S6-AT-V11-001",
    "venue": "BINANCE",
    "account_id": "BINANCE-FUTURES",
    "position_mode": "HEDGING",
    "readiness_client_id": "BINANCE",
    "instrument_id": "ETHUSDT-PERP.BINANCE",
    "cache_position_id": "BINANCE-ETHUSDT-LONG",
    "journal_cache_position_id": "S6-ETHUSDT-LEGACY-001",
    "reported_position_id": "BINANCE-ETHUSDT-LONG",
    "opening_client_order_id": "S6-AT-V11-001-20261019-0007",
    "direction": "LONG",
    "cache_quantity": "0.250000000000",
    "reported_quantity": "0.250000000000",
    "cache_entry_price": "3125.500000000000",
    "reported_entry_price": "3125.500000000000",
    "journal_quantity": "0.250000000000",
    "journal_entry_price": "3125.500000000000",
    "reported_observed_at": "2026-10-19T08:14:59.900000Z",
    "readiness_evidence_received_at": "2026-10-19T08:15:00Z",
    "journal_identity_revision": 7,
    "journal_position_mode_source": "runner_config",
    "scope_complete": True,
    "automated_decision": "needs_decision",
    "decision_reason_codes": ["automatic_enqueue_disabled"],
    "lifecycle_state": "needs_decision",
    "command_eligible": True,
    "command_id": None,
    "command_status": None,
    "verification_state": None,
    "verification_attempts": None,
    "occurrence_count": 4,
    "first_seen_at": "2026-10-19T08:00:00Z",
    "last_seen_at": "2026-10-19T08:15:00Z",
}

MANUAL_REVIEW = {
    **SUMMARY,
    "repair_id": 43,
    "candidate_version": 8,
    "cache_position_id": "BINANCE-ETHUSDT-SHORT",
    "journal_cache_position_id": "S6-ETHUSDT-LEGACY-002",
    "reported_position_id": "BINANCE-ETHUSDT-SHORT",
    "opening_client_order_id": "S6-AT-V11-001-20261019-0008",
    "direction": "SHORT",
    "lifecycle_state": "pending_verification",
    "command_eligible": False,
    "command_id": 902,
    "command_status": "done",
    "verification_state": "manual_review_required",
    "verification_attempts": 5,
}


def _summary(version=None):
    row = dict(SUMMARY)
    row["candidate_version"] = STATE["version"] if version is None else version
    if STATE["command"] is not None:
        row.update(
            command_eligible=False,
            command_id=901,
            command_status="pending",
            decision_reason_codes=["automatic_enqueue_disabled"],
        )
    return row


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(MANAGER), **kwargs)

    def log_message(self, *_args):
        return

    def _json(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            html = _get_dashboard_html()
            html = html.replace(
                "https://unpkg.com/react@18.3.1/umd/react.development.js",
                "/static/vendor/react.development.js",
            ).replace(
                "https://unpkg.com/react-dom@18.3.1/umd/react-dom.development.js",
                "/static/vendor/react-dom.development.js",
            )
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Set-Cookie", "nautilus_csrf=fixture-token; Path=/; SameSite=Strict")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/v1/ping":
            self._json({"ok": True})
            return
        if path == "/api/v1/strategies":
            self._json({"strategies": []})
            return
        if path == "/__fixture/reset":
            STATE.update(command=None, version=3)
            self._json({"ok": True})
            return
        if path == "/__fixture/advance-candidate":
            STATE.update(command=None, version=4)
            self._json({"candidate_version": 4})
            return
        if path == "/api/v1/identity-repairs":
            self._json(
                {
                    "contract_version": 1,
                    "auto_enqueue_enabled": False,
                    "total": 2,
                    "limit": 50,
                    "offset": 0,
                    "repairs": [_summary(), dict(MANUAL_REVIEW)],
                }
            )
            return
        if path == "/api/v1/identity-repairs/42":
            self._json(
                {
                    "contract_version": 1,
                    "auto_enqueue_enabled": False,
                    "repair": {
                        **_summary(),
                        "evidence_checks": {
                            "native_readiness": True,
                            "identity_mismatch": True,
                            "position_mode_matches": True,
                            "position_mode_source": True,
                            "opening_order_matches": True,
                            "direction_matches": True,
                            "quantity_matches": True,
                            "entry_price_matches": True,
                            "no_conflicting_candidate": True,
                            "freshness_validated_at_observation": True,
                        },
                    },
                    "observations": [],
                    "audit": [
                        {
                            "audit_id": 1,
                            "event_type": "detected",
                            "actor": f"strategy_user-v{STATE['version']}",
                            "candidate_version": STATE["version"],
                            "created_at": "2026-10-19T08:15:00Z",
                        }
                    ],
                    "command": None,
                }
            )
            return
        if path == "/__fixture/last-command":
            self._json(STATE["command"] or {})
            return
        if path == "/api/v1/events":
            body = b": fixture\n\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path.startswith("/api/v1/"):
            self._json({})
            return
        super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        if path != "/api/v1/identity-repairs/commands":
            self._json({}, status=404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        if set(payload) != {"repair_id", "expected_candidate_version"}:
            self._json({"detail": "unexpected fields"}, status=422)
            return
        expected = {"repair_id": 42, "expected_candidate_version": STATE["version"]}
        if payload != expected:
            self._json({"detail": "candidate changed"}, status=409)
            return
        if self.headers.get("X-CSRF-Token") != "fixture-token":
            self._json({"detail": "Missing CSRF token"}, status=403)
            return
        STATE["command"] = payload
        self._json(
            {
                "command_id": 901,
                "repair_id": 42,
                "candidate_version": STATE["version"],
                "status": "queued",
            }
        )


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
