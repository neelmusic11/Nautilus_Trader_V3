"""Local PF10.3 exercise only. No bot, live recipient or remediation path."""

from dataclasses import dataclass
import re
from threading import Lock
from uuid import uuid4


@dataclass(frozen=True)
class Delivery:
    alert_id: str
    recipient: str
    receipt_id: str
    at_ms: int


def _time(value):
    return type(value) is int and 0 < value < 2**53


class SyntheticRelay:
    """One critical incident from a trusted local assess_monitoring result.

    The two local consumers must retrieve the incident independently.
    Receipt retrieval is not acknowledgement. Discarding this instance
    loses the exercise; nothing here proves external or durable delivery.
    """

    def __init__(self, incident: dict, *, deadline_ms: int):
        health = incident.get("health")
        alert_id = incident.get("alert_id")
        if not (
            incident.get("contract") == "V4-PF10.3"
            and incident.get("host_verified") is False
            and incident.get("release_eligible") is False
            and incident.get("alert_outcome") == "MISSING"
            and type(alert_id) is str and re.fullmatch("[0-9a-f]{64}", alert_id)
            and type(incident.get("findings")) is list and incident["findings"]
            and type(health) is dict and health.get("entry_admission") == "DENY"
            and health.get("trading_readiness") == "DENY"
            and health.get("auto_remediation") is False
            and health.get("venue_mutation") is False
            and _time(health.get("as_of_ms")) and _time(deadline_ms)
            and deadline_ms > health["as_of_ms"]
        ):
            raise ValueError("open synthetic incident and acknowledgement deadline required")
        self._id = alert_id
        self._raised = self._now = health["as_of_ms"]
        self._deadline = deadline_ms
        self._lock = Lock()
        self._deliveries: dict[str, Delivery] = {}
        self._acknowledged = False

    def _advance(self, at_ms):
        if not _time(at_ms) or at_ms < self._now:
            raise ValueError("invalid exercise time")
        self._now = at_ms

    def receive(self, recipient: str, at_ms: int) -> Delivery:
        """Consume exactly one notice from the named in-process mailbox."""
        with self._lock:
            self._advance(at_ms)
            if (type(recipient) is not str or recipient not in ("primary", "escalation")
                    or recipient in self._deliveries):
                raise ValueError("invalid or repeated recipient")
            delivery = Delivery(self._id, recipient, uuid4().hex, at_ms)
            if any(d.receipt_id == delivery.receipt_id for d in self._deliveries.values()):
                raise ValueError("duplicate delivery identity")
            self._deliveries[recipient] = delivery
            return delivery

    def acknowledge(self, delivery: Delivery, at_ms: int) -> None:
        with self._lock:
            self._advance(at_ms)
            if (type(delivery) is not Delivery or self._deliveries.get("primary") is not delivery
                    or self._acknowledged or at_ms > self._deadline):
                raise ValueError("missing, mismatched, late or repeated acknowledgement")
            self._acknowledged = True

    def receipt(self, at_ms: int) -> dict:
        """PF7.3 input for a fresh assessment, never an activation decision."""
        with self._lock:
            self._advance(at_ms)
            primary = self._deliveries.get("primary")
            return {
                "alert_id": self._id, "severity": "critical",
                "raised_at_ms": self._raised, "as_of_ms": at_ms,
                "delivery_required": True, "handler_auto_remediation": False,
                "delivery_attempts": [] if primary is None else [{
                    "channel": "synthetic", "receipt_id": primary.receipt_id,
                    "result": "delivered",
                }],
                "acknowledgement": {
                    "status": "acknowledged" if self._acknowledged else "pending",
                    "deadline_ms": self._deadline,
                },
                "escalation": [] if "escalation" not in self._deliveries else [{
                    "recipient": "synthetic-escalation", "result": "delivered",
                }],
            }
