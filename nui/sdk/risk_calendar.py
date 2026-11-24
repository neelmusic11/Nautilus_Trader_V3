"""One DST-correct deployment risk-calendar boundary contract."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def validate_iana_timezone(value: str) -> str:
    """Return a canonical accepted IANA key or fail closed."""
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError("risk timezone must be a non-empty trimmed IANA name")
    try:
        zone = ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"invalid IANA risk timezone: {value!r}") from exc
    if zone.key != value:
        raise ValueError(f"invalid IANA risk timezone: {value!r}")
    return value


@dataclass(frozen=True)
class RiskDayWindow:
    risk_date: date
    timezone_name: str
    start_utc: datetime
    end_utc: datetime


def risk_day_window(risk_date: date, timezone_name: str) -> RiskDayWindow:
    """Convert ``[local midnight, next local midnight)`` to UTC."""
    if not isinstance(risk_date, date) or isinstance(risk_date, datetime):
        raise TypeError("risk_date must be a date")
    name = validate_iana_timezone(timezone_name)
    zone = ZoneInfo(name)
    start_local = datetime.combine(risk_date, time.min, tzinfo=zone)
    end_local = datetime.combine(risk_date + timedelta(days=1), time.min, tzinfo=zone)
    return RiskDayWindow(
        risk_date=risk_date,
        timezone_name=name,
        start_utc=start_local.astimezone(timezone.utc),
        end_utc=end_local.astimezone(timezone.utc),
    )


def risk_day_for_instant(instant: datetime, timezone_name: str) -> RiskDayWindow:
    if not isinstance(instant, datetime) or instant.tzinfo is None:
        raise ValueError("instant must be timezone-aware")
    name = validate_iana_timezone(timezone_name)
    return risk_day_window(instant.astimezone(ZoneInfo(name)).date(), name)


def journal_baseline_amount(
    epoch_opening_amount: Decimal,
    journal_events: Iterable[object],
    window: RiskDayWindow,
    *,
    currency: str = "USDT",
    asset: str = "USDT",
) -> Decimal:
    """Rebuild the risk-day opening amount from immutable journal events."""
    if not isinstance(epoch_opening_amount, Decimal) or not epoch_opening_amount.is_finite():
        raise ValueError("epoch opening amount must be a finite Decimal")
    boundary_ms = int(window.start_utc.timestamp() * 1000)
    total = epoch_opening_amount
    for event in journal_events:
        amount = getattr(event, "amount", None)
        event_time_ms = getattr(event, "event_time_ms", None)
        event_currency = getattr(event, "currency", currency)
        event_asset = getattr(event, "asset", asset)
        if (
            isinstance(amount, Decimal)
            and amount.is_finite()
            and isinstance(event_time_ms, int)
            and event_time_ms < boundary_ms
            and getattr(event, "event_type", None) != "OPENING_ALLOCATION"
            and event_currency == currency
            and event_asset == asset
        ):
            total += amount
    return total
