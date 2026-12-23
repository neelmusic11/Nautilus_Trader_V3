"""Serve only the PF9 static assets and one synthetic PF7 projection on loopback."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from nui.sdk.api_contract import (  # noqa: E402
    build_command_receipt,
    build_projection_envelope,
    build_recovery_receipt,
)


ASSETS = {
    f"/static/{name}": ROOT / "nui/manager/static" / name
    for name in (
        "v3/v4.html",
        "v3/styles.css",
        "v3/v4.css",
        "v3/v4.js",
        "vendor/react.development.js",
        "vendor/react-dom.development.js",
        "v3/fonts/inter-tight-var.woff2",
        "v3/fonts/jetbrains-mono-var.woff2",
    )
}


def projection(now):
    metrics = {
        "equity": (
            "12345.000000000000000123",
            "Account equity at the valuation instant",
        ),
        "net_pnl": ("176.4200", "Realised and unrealised PnL after costs"),
        "realised_pnl": ("201.5200", "Net realised PnL after fees and funding"),
        "unrealised_pnl": ("-25.1000", "Open position PnL at the mark"),
        "exposure": ("4210.40", "Gross marked exposure across open positions"),
        "external_flows": ("0.00", "Net external transfers over the reporting period"),
    }
    sections = {
        "strategies": [
            dict(
                strategy_id="A",
                name="Atlas",
                state="PAUSED",
                account="Fixture 01",
                mode="HEDGING",
            ),
            dict(
                strategy_id="B",
                name="Beacon",
                state="STOPPED",
                account="Fixture 02",
                mode="NETTING",
            ),
        ],
        "positions": [
            dict(
                strategy_id="A",
                instrument="BTCUSDT",
                side="LONG",
                quantity="0.0400",
                unrealised_pnl="-25.1000",
            )
        ],
        "orders": [
            dict(
                strategy_id="A",
                order_id="O-82",
                instrument="BTCUSDT",
                state="PROTECTED",
            )
        ],
        "executions": [
            dict(
                strategy_id="A",
                execution_id="E-43",
                instrument="BTCUSDT",
                price="104012.10",
                fill_type="Partial fill",
                quantity="0.020",
                order_id="O-81",
            )
        ],
        "reconciliation": [
            dict(
                check_id="Check 42",
                state="Uncertain",
                coverage="Incomplete",
                detail="Order acknowledgement pending",
            )
        ],
        "analytics": [
            dict(
                strategy_id="A",
                period="Day 1",
                equity="12168.5800",
                net_pnl="82.90",
                drawdown="0.012",
            ),
            dict(
                strategy_id="A",
                period="Day 2",
                equity="12345.0000",
                net_pnl="176.4200",
                daily_pnl="93.5200",
                daily_return="0.00763",
                cumulative_return="0.01450",
                cumulative_pnl="176.4200",
                exposure="4210.40",
                trade_count="8",
                win_rate="0.375",
                drawdown="0.005",
            ),
            dict(
                strategy_id="B",
                period="Day 2",
                equity="1800.00",
                net_pnl="0.00",
                drawdown="0.000",
            ),
        ],
        "journal": [
            dict(
                strategy_id="A",
                event_id="J-42",
                asset="USDT",
                amount="-0.00412000",
                source_event="E-43",
                correction_of=None,
            )
        ],
        "health": [
            dict(
                component="Reconciliation", state="Degraded", detail="One pending check"
            )
        ],
        "alerts": [dict(severity="Warning", detail="Verify execution reports")],
        "logs": [
            dict(
                strategy_id="A",
                at="08:10 UTC",
                level="INFO",
                message="Paused by operator",
            ),
            dict(
                strategy_id="B",
                at="08:20 UTC",
                level="INFO",
                message="OTHER-STRATEGY-ONLY",
            ),
        ],
        "data": [
            dict(
                instrument="BTCUSDT",
                bar_type="1m",
                state="Current",
                subscription="Fixture",
                warmup="Ready",
                gaps="None observed",
                backfill="Idle",
                last_update="08:10 UTC",
            )
        ],
        "exchanges": [
            dict(
                venue="Binance",
                mode="Synthetic",
                state="Isolated",
                account="Fixture 01",
                rate_budget="Not applicable",
                access_health="Disabled",
            )
        ],
        "deployment": [
            dict(
                deployment_id="fixture",
                digest="sha256:" + "b" * 64,
                state="Disabled",
                build="Synthetic",
                schema="Fixture",
                backup="Not configured",
            )
        ],
        "config": [dict(strategy_id="A", config_id="config-a", config_sha256="a" * 64)],
        "metadata": [dict(strategy_id="A", version="1.0", source_commit="a" * 40)],
        "risk": [dict(strategy_id="A", rule="Entry limit", state="Blocked")],
        "plan": [dict(strategy_id="A", step="Confirm protection", state="Pending")],
        "reports": [dict(name="Daily account", state="Unknown")],
    }
    for name, key in {
        "analytics": "period",
        "orders": "order_id",
        "executions": "execution_id",
        "risk": "rule",
        "plan": "step",
        "config": "config_id",
        "metadata": "version",
    }.items():
        sections[name].append(
            dict(sections[name][0], strategy_id="B", **{key: "OTHER-STRATEGY-ONLY"})
        )
    commands = []
    for state in ("queued", "claimed", "dispatched", "uncertain", "verified", "failed"):
        receipt = build_command_receipt(
            command_id="cmd-" + state,
            correlation_id="corr-" + state,
            idempotency_key="key-" + state,
            command="resume",
            state=state,
            outcome_type=state.upper(),
            outcome_known=state != "uncertain",
            as_of_ms=now,
            reason={
                "failed": "Risk stop persists",
                "uncertain": "Awaiting reconciliation",
            }.get(state),
        )
        commands.append(dict(receipt, strategy_id="A"))
    commands.append(
        dict(
            commands[0],
            strategy_id="B",
            command_id="OTHER-STRATEGY-ONLY",
            correlation_id="corr-b",
            idempotency_key="key-b",
        )
    )
    recovery = build_recovery_receipt(
        episode_id="episode-1",
        operation_id="operation-1",
        correlation_id="corr-recovery",
        idempotency_key="key-recovery",
        outcome_type="UNCERTAIN",
        outcome_known=False,
        verification_state="unknown",
        as_of_ms=now,
        reason="Awaiting venue evidence",
    )
    return build_projection_envelope(
        resource="dashboard",
        method="nt-v4-pnl",
        method_version="1.0.0",
        state="fresh",
        as_of_ms=now,
        reason=None,
        source=dict(
            kind="synthetic",
            read_only=True,
            source_generation="epoch:7",
            journal_watermark="journal:42",
        ),
        payload=dict(
            fields={
                name: dict(unit=unit, definition=definition)
                for name, (unit, definition) in {
                    "daily_pnl": ("USDT", "Reporting period result after fees"),
                    "equity": ("USDT", "Strategy equity at period end"),
                    "exposure": ("USDT", "Gross marked strategy exposure at period end"),
                    "net_pnl": ("USDT", "Strategy result after fees and funding"),
                    "unrealised_pnl": ("USDT", "Open position result at the mark"),
                    "cumulative_pnl": ("USDT", "Net result since epoch start"),
                    "daily_return": ("ratio", "Daily cash-flow-adjusted return"),
                    "cumulative_return": (
                        "ratio",
                        "Cash-flow-adjusted return since epoch start",
                    ),
                    "drawdown": (
                        "ratio",
                        "Cash-flow-adjusted decline from peak equity",
                    ),
                    "win_rate": (
                        "ratio",
                        "Winning trades as a fraction of closed trades",
                    ),
                    "trade_count": ("trades", "Closed trades in the period"),
                    "quantity": ("BTC", "Quantity of the instrument"),
                    "price": ("USDT", "Execution price per unit"),
                    "amount": ("asset", "Signed change in the indicated asset"),
                }.items()
            },
            valuation=dict(
                scope="Fixture portfolio",
                currency="USDT",
                source="Synthetic marks",
                coverage="complete",
                valued_at_ms=now - 100,
                calculated_at_ms=now,
            ),
            metrics={
                k: dict(value=v, definition=d, state="KNOWN", unit="USDT")
                for k, (v, d) in metrics.items()
            },
            sections=sections,
            commands=commands,
            recoveries=[dict(recovery, strategy_id="A")],
        ),
    )


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/v4/dashboard":
            from nui.manager.v4_dashboard import dashboard_projection

            now = time.time_ns() // 1_000_000
            body = json.dumps(
                dashboard_projection(projection(now), now_ms=now)
            ).encode()
            content_type = "application/json"
        elif self.path in ASSETS and ASSETS[self.path].is_file():
            body = ASSETS[self.path].read_bytes()
            content_type = mimetypes.guess_type(self.path)[0]
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
