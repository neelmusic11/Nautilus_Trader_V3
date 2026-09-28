from __future__ import annotations

import hashlib
import pathlib
import re


ROOT = pathlib.Path(__file__).resolve().parents[1]
INIT = ROOT / "postgres" / "init"
ROLLBACK = ROOT / "postgres" / "rollback"

LEGACY_55_CHECKSUM = "7a4e0bfb965a52bd0f95ead24832ff63"

_TAIL_RE = re.compile(
    r"^INSERT INTO schema_migrations\(filename, checksum\) VALUES "
    r"\('([^']+)', '([a-f0-9]{32})'\) ON CONFLICT DO NOTHING;\s*$",
)
_CONST_RE = re.compile(
    r"(?P<name>legacy_checksum|corrected_checksum)\s+CONSTANT\s+text\s+:=\s+'(?P<value>[a-f0-9]{32})';"
)


def _body_and_tail(path: pathlib.Path) -> tuple[str, tuple[str, str]]:
    lines = path.read_text().splitlines()
    end = len(lines)
    while end > 0 and lines[end - 1].strip() == "":
        end -= 1
    assert end > 0, f"{path.name} is empty"
    match = _TAIL_RE.match(lines[end - 1])
    assert match is not None, f"{path.name} is missing schema_migrations tail"
    end -= 1
    while end > 0 and lines[end - 1].strip() == "":
        end -= 1
    body = "\n".join(lines[:end]) + ("\n" if end > 0 else "")
    return body, (match.group(1), match.group(2))


def test_55_strategy_capital_pnl_summary_tail_matches_body_checksum() -> None:
    migration = INIT / "55_strategy_capital_pnl_summary.sql"
    body, (filename, checksum) = _body_and_tail(migration)

    assert filename == migration.name
    assert checksum == hashlib.md5(body.encode("utf-8")).hexdigest()
    assert checksum != LEGACY_55_CHECKSUM
    assert "CREATE OR REPLACE FUNCTION strategy_capital_pnl_summary" in body
    assert "verified_realized_pnl(" in body


def test_55_strategy_capital_pnl_summary_uses_columns_available_in_init_schema() -> None:
    body, _ = _body_and_tail(INIT / "55_strategy_capital_pnl_summary.sql")

    assert "stake_amount_num" not in body
    assert "current_price_num" not in body
    assert "upnl_usdt_num" not in body
    assert "lt.stake_amount::numeric" in body
    assert "lt.current_price::numeric" in body
    assert "lt.upnl_usdt::numeric" in body


def test_55a_checksum_repair_is_guarded_and_idempotent() -> None:
    body55, (_, corrected_checksum) = _body_and_tail(
        INIT / "55_strategy_capital_pnl_summary.sql"
    )
    repair = INIT / "55a_strategy_capital_pnl_summary_checksum_repair.sql"
    src = repair.read_text()
    constants = {m.group("name"): m.group("value") for m in _CONST_RE.finditer(src)}

    assert hashlib.md5(body55.encode("utf-8")).hexdigest() == corrected_checksum
    assert constants == {
        "legacy_checksum": LEGACY_55_CHECKSUM,
        "corrected_checksum": corrected_checksum,
    }
    assert "FOR UPDATE" in src
    assert "current_checksum = corrected_checksum" in src
    assert "current_checksum = legacy_checksum" in src
    assert "RAISE EXCEPTION" in src
    assert "refusing arbitrary mismatch" in src


def test_54_55_and_55a_rollbacks_are_present() -> None:
    for name in (
        "54_verified_realized_pnl_function",
        "55_strategy_capital_pnl_summary",
        "55a_strategy_capital_pnl_summary_checksum_repair",
    ):
        assert (ROLLBACK / f"{name}.rollback.sql").exists()
