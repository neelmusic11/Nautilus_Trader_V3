"""Offline PF10.3 observation of the disabled synthetic topology only.

The caller must authenticate the PF10.1 manifest, PF10.2 baseline pin, clock
and complete, redacted observations independently. No collection or effects.
"""

import hashlib
import json
import re

from .operational_controls_contract import build_alert_receipt, build_health_snapshot

MAX_JSON_COUNT = (1 << 53) - 1
# Match the role-local client's receive timeout. A late observation cannot
# be used even if its contents satisfy the aggregate ten-second window.
_ROLE_REPLY_MS = 500

_WRITERS = {
    "manager", "supervisor", "strategy", "recovery-worker", "ingestion",
    "accounting-coordinator", "spot-accounting-coordinator", "backup-scheduler",
}
# Ongoing Compose health edges. A completed migration is not a writer's DB probe.
_DEPENDENCIES = {
    "manager:redis", "supervisor:manager", "binance-data-updater:instrument-provider",
    "ingestion:binance-data-updater", "ingestion:instrument-provider",
    "strategy:supervisor", "strategy:ingestion", "strategy:instrument-provider",
} | {f"{writer}:postgres" for writer in _WRITERS}
_SERVICES = _WRITERS | {
    "postgres", "migrate", "redis", "instrument-provider", "binance-data-updater",
    "telegram-relay", "health-monitor",
}
_ALIASES = {
    "migrate": "manager", "supervisor": "manager", "recovery-worker": "manager",
    "strategy": "runner", "spot-accounting-coordinator": "accounting-coordinator",
}
_DIMENSIONS = {"command", "recovery", "accounting", "market_data"}
_STORAGE = {"logs", "pgdata", "catalog", "backups"}


def _pin(value):
    # PF10.2 uses compact, sorted ASCII documents. The manifest has
    # already passed PF10.1; this projection cannot establish its trust.
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                     separators=(",", ":")).encode("ascii")
    return hashlib.sha256(raw).hexdigest()


def _object(value):
    return value if type(value) is dict else {}


def _digest(value, prefix=""):
    return (type(value) is str and value != prefix + "0" * 64
            and re.fullmatch(prefix + "[0-9a-f]{64}", value) is not None)


def _inventory(manifest, baseline, pin):
    images = _object(manifest.get("images"))
    rows = _object(baseline.get("services"))
    if not (
        _digest(pin) and pin == _pin(baseline)
        and baseline.keys() == {"manifest_sha256", "project", "services"}
        and baseline["manifest_sha256"] == _pin(manifest)
        and type(baseline["project"]) is str
        and re.fullmatch("[a-z0-9][a-z0-9_-]{0,62}", baseline["project"])
        and manifest.get("schema") == "nt-v4-core-integrity/1"
        and manifest.get("scope") == "synthetic-core"
        and manifest.get("strategies") == []
        and rows.keys() == _SERVICES
        and images.keys() == {_ALIASES.get(s, s) for s in _SERVICES}
    ):
        raise ValueError("invalid synthetic monitoring baseline")
    containers = set()
    identities = {}
    for name, raw in rows.items():
        row = _object(raw)
        role = _ALIASES.get(name, name)
        image = _object(images[role])
        repo = "ghcr.io/neelmusic11/nt-v4-" + role
        if not (
            row.keys() == {"id", "image", "image_id", "writer"}
            and row["writer"] is (name in _WRITERS)
            and image.get("repository") == repo
            and _digest(image.get("digest"), "sha256:")
            and row["image"] == repo + "@" + image["digest"]
            and _digest(row["id"]) and row["id"] not in containers
            and _digest(row["image_id"], "sha256:")
            and identities.setdefault(role, row["image_id"]) == row["image_id"]
        ):
            raise ValueError("invalid synthetic service identity")
        containers.add(row["id"])
    # Each synthetic config includes its role label. Only aliases can share it.
    if len(set(identities.values())) != len(identities):
        raise ValueError("conflicting role images")
    return rows


def _recent(value, at, now):
    return type(value) is int and 0 < value <= at and 0 <= now - value < 10_000


def _reachable(probe, source_id, target_id, at, now, *, since=0):
    return (
        probe.keys() == {"source_id", "target_id", "observed_ms", "reachable"}
        and type(probe["source_id"]) is str and probe["source_id"] == source_id
        and type(probe["target_id"]) is str and probe["target_id"] == target_id
        and _recent(probe["observed_ms"], at, now) and since <= probe["observed_ms"]
        and probe["reachable"] is True
    )


def make_role_probe(*, role, manifest, baseline, baseline_sha256, observe, clock_ms):
    """Build the Boolean callback for this role's synthetic readiness responder.

    The caller owns the bounded observation and trusted millisecond clock.
    Read local status and only this consumer's paths, never global readiness.
    Pass the responder's role on each query. Direct calls without a role
    check only this probe's own inventory. Recreate on inventory change.
    No host or trading authority.
    """
    if type(role) is not str or role not in _SERVICES or role == "migrate":
        raise ValueError("expected long-running synthetic role")
    rows = _inventory(_object(manifest), _object(baseline), baseline_sha256)
    source_id = rows[role]["id"]
    targets = {
        link: rows[link.split(":")[1]]["id"]
        for link in _DEPENDENCIES if link.startswith(role + ":")
    }

    def ready(requested_role: str = role) -> bool:
        if type(requested_role) is not str or requested_role != role:
            return False
        try:
            start = clock_ms()
            if type(start) is not int or not 0 < start <= MAX_JSON_COUNT:
                return False
            result = _object(observe())
            now = clock_ms()
            at = result.get("at_ms")
            links = result.get("dependencies")
            return (
                type(now) is int and now <= MAX_JSON_COUNT and 0 <= now - start < _ROLE_REPLY_MS
                and type(at) is int and start <= at <= now
                and result.keys() == {
                    "role", "source_id", "baseline_sha256", "at_ms", "ready", "dependencies",
                }
                and type(result["role"]) is str and result["role"] == role
                and type(result["source_id"]) is str and result["source_id"] == source_id
                and type(result["baseline_sha256"]) is str and result["baseline_sha256"] == baseline_sha256
                and result["ready"] is True
                and type(links) is dict and links.keys() == targets.keys()
                and all(
                    _reachable(_object(links[key]), source_id, target_id, at, now, since=start)
                    for key, target_id in targets.items()
                )
            )
        except Exception:  # Clock and collector errors cannot reuse an earlier answer.
            return False

    return ready


def _percent(value, minimum):
    return type(value) is int and minimum <= value <= 100


def _service(name, identity, observation, at, now, findings):
    row = _object(observation)
    fields = {"observed_ms", "log_ms", "restart", "restarts", "state", "ready", "exit_code"}
    if not row:
        findings.append("missing:" + name)
        return False
    if (row.keys() != identity.keys() | fields or row["writer"] is not identity["writer"]
            or any(row[k] != value for k, value in identity.items())):
        findings.append("identity:" + name)
        return False
    if row["restart"] != "no" or type(row["restarts"]) is not int or row["restarts"] != 0:
        findings.append("restart:" + name)
    if not _recent(row["observed_ms"], at, now):
        findings.append("probe:" + name)
        return False
    if not _recent(row["log_ms"], at, now):
        findings.append("logs:" + name)
    if name == "migrate":
        if (row["state"] != "exited" or row["ready"] is not False
                or type(row["exit_code"]) is not int or row["exit_code"] != 0):
            findings.append("completion:" + name)
            return False
    elif row["state"] != "running" or row["exit_code"] is not None:
        findings.append("liveness:" + name)
        return False
    elif row["ready"] is not True:
        findings.append("readiness:" + name)
    return True


def _alert(alert, alert_id, at, now):
    if alert is None:
        return "MISSING" if alert_id else "NOT_REQUIRED"
    if not alert_id or _object(alert).keys() != {
        "alert_id", "severity", "raised_at_ms", "as_of_ms", "delivery_required",
        "handler_auto_remediation", "delivery_attempts", "acknowledgement", "escalation",
    }:
        return "DENY_INVALID_ALERT"
    if (
        _object(alert["acknowledgement"]).keys() != {"status", "deadline_ms"}
        or type(alert["delivery_attempts"]) is not list
        or type(alert["escalation"]) is not list
        or any(_object(row).keys() != {"channel", "receipt_id", "result"}
               for row in alert["delivery_attempts"])
        or any(_object(row).keys() != {"recipient", "result"} for row in alert["escalation"])
    ):
        return "DENY_INVALID_ALERT"
    try:
        receipt = build_alert_receipt(alert)
    except (TypeError, ValueError):
        return "DENY_INVALID_ALERT"
    # The local relay has one mailbox per recipient and opens before
    # its deadline. Leave incomplete histories to the PF7.3 outcome.
    if (
        len(receipt["delivery_attempts"]) > 1
        or len(receipt["escalation"]) > 1
        or receipt["acknowledgement"]["deadline_ms"] <= receipt["raised_at_ms"]
    ):
        return "DENY_INVALID_ALERT"
    if not (
        alert_id and receipt["alert_id"] == alert_id and receipt["severity"] == "critical"
        and 0 < at <= receipt["raised_at_ms"] <= receipt["as_of_ms"] == now
        and receipt["acknowledgement"]["deadline_ms"] <= MAX_JSON_COUNT
        and all(item["channel"] == "synthetic" for item in receipt["delivery_attempts"])
        and all(item["recipient"] == "synthetic-escalation"
                and item["result"] == "delivered" for item in receipt["escalation"])
    ):
        return "DENY_UNRELATED_ALERT"
    return receipt["outcome"]


def assess_monitoring(*, manifest, baseline, baseline_sha256, capture, now_ms, alert=None):
    """Return redacted faults. Synthetic service readiness never authorizes trading."""
    if type(now_ms) is not int or not 0 < now_ms <= MAX_JSON_COUNT:
        raise ValueError("trusted evaluation time required")
    rows = _inventory(_object(manifest), _object(baseline), baseline_sha256)
    capture = _object(capture)
    findings = []
    # Dependency evidence is required for readiness, not process liveness.
    if capture.keys() - {"dependencies"} != {
        "baseline_sha256", "at_ms", "services", "authority", "strategies",
        "venue_access", "auto_remediation", "backup_ms", "freshness_ms",
        "free_percent", "rate_remaining_percent",
    } or capture.get("baseline_sha256") != baseline_sha256:
        findings.append("capture")
    at = capture.get("at_ms")
    if not _recent(at, now_ms, now_ms):
        findings.append("clock")
        at = 0
    if (capture.get("authority") != "DISABLED" or capture.get("strategies") != []
            or capture.get("venue_access") is not False
            or capture.get("auto_remediation") is not False):
        findings.append("authority")

    observed = _object(capture.get("services"))
    if observed.keys() != _SERVICES:
        findings.append("inventory")
    alive = not findings
    for name in sorted(rows):
        if not _service(name, rows[name], observed.get(name), at, now_ms, findings):
            alive = False

    dependencies = _object(capture.get("dependencies"))
    if dependencies.keys() != _DEPENDENCIES:
        findings.append("dependencies")
    for link in sorted(_DEPENDENCIES):
        source, target = link.split(":")
        probe = _object(dependencies.get(link))
        if not _reachable(probe, rows[source]["id"], rows[target]["id"], at, now_ms):
            findings.append("dependency:" + link)

    freshness = _object(capture.get("freshness_ms"))
    free = _object(capture.get("free_percent"))
    if freshness.keys() != _DIMENSIONS or free.keys() != _STORAGE:
        findings.append("coverage")
    for name in sorted(_DIMENSIONS):
        if not _recent(freshness.get(name), at, now_ms):
            findings.append("stale:" + name)
    for name in sorted(_STORAGE):
        if not _percent(free.get(name), 10):
            findings.append("disk:" + name)
    if not _percent(capture.get("rate_remaining_percent"), 1):
        findings.append("rate")
    backup = capture.get("backup_ms")
    if type(backup) is not int or not 0 < backup <= at or now_ms - backup > 300_000:
        findings.append("backup")

    # Disabled strategies can never pass PF7.3 entry admission. Keep the
    # independent service/storage faults even when PF7.3 denies at the probe.
    health = build_health_snapshot({
        "as_of_ms": now_ms, "declared_services": sorted(rows),
        "observed_services": sorted(_SERVICES.intersection(observed)),
        "declared_strategies": [], "observed_strategies": [],
        "probes": {
            "liveness": "healthy" if alive else "failed",
            "readiness": "not_ready" if findings else "ready",
            "trading_readiness": "not_ready",
        },
        "freshness": {}, "operations": {}, "no_unsafe_auto_remediation": True,
    })
    # Distinct captures can have the same timestamp and summary (e.g.
    # revoked authority vs. an attempted restart). Never reuse their ack.
    try:
        alert_id = _pin(["PF10.3/1", baseline_sha256, capture, findings]) if findings else None
    except (TypeError, ValueError, RecursionError):
        # Non-canonical evidence cannot support a correlated receipt.
        alert_id = None
    return {
        "contract": "V4-PF10.3", "baseline_sha256": baseline_sha256,
        "health": health, "findings": findings, "alert_id": alert_id,
        "alert_outcome": ("DENY_INVALID_CAPTURE" if findings and not alert_id
                          else _alert(alert, alert_id, at, now_ms)),
        "host_verified": False, "release_eligible": False,
    }


def assess_platform_monitoring(
    *, target_platform, image_binding, manifest, baseline, baseline_sha256,
    capture, now_ms, alert=None,
):
    """Require the independently verified §20.89 result for this synthetic cut.

    Supply the target separately and pass check_image_binding's trusted
    in-memory output, never claims from the monitored services. This checks
    consistency, not evidence authenticity or the running host.
    """
    rows = _inventory(_object(manifest), _object(baseline), baseline_sha256)
    platforms = {"linux/amd64", "linux/arm64"}
    images = manifest["images"]
    binding = _object(image_binding)
    configs = _object(binding.get("config_digests"))
    if not (
        type(target_platform) is str and target_platform in platforms
        and binding.keys() == {
            "integrity_checked", "manifest_sha256", "signature_verified",
            "runtime_verified", "release_eligible", "config_digests",
        }
        and binding["manifest_sha256"] == baseline["manifest_sha256"]
        and binding["integrity_checked"] is True
        and binding["signature_verified"] is False
        and binding["runtime_verified"] is False
        and binding["release_eligible"] is False
        and configs.keys() == images.keys()
    ):
        raise ValueError("invalid synthetic platform binding")

    # An index, child manifest and config have different identities.
    seen = set()
    for role, image in images.items():
        children = _object(image.get("platforms"))
        pair = _object(configs[role])
        if children.keys() != platforms or pair.keys() != platforms:
            raise ValueError("incomplete platform inventory")
        for digest in (image["digest"], *children.values(), *pair.values()):
            if not _digest(digest, "sha256:") or digest in seen:
                raise ValueError("invalid platform digest")
            seen.add(digest)
    for name, row in rows.items():
        if row["image_id"] != configs[_ALIASES.get(name, name)][target_platform]:
            raise ValueError("service platform mismatch")

    return assess_monitoring(
        manifest=manifest, baseline=baseline, baseline_sha256=baseline_sha256,
        capture=capture, now_ms=now_ms, alert=alert,
    )
