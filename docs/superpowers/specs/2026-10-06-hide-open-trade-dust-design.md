# Hide Sub-Dollar Open Trades

## Goal

Reduce clutter in the NUI open-positions report by hiding leftover open trades whose marked USD value is less than $1, while preserving access to them.

## Scope

- Add a local UI toggle in `PositionsReport` labelled `Hide < $1`.
- Start with the toggle enabled.
- Filter only positions with a known, positive marked notional below $1.
- Keep rows whose marked value cannot be determined (including missing or zero last price) visible so the filter cannot conceal data-quality issues.
- Apply the filter before the existing sort and rendering flow.

## Non-goals

- Do not alter database queries, position reconciliation, trade commands, portfolio KPIs, or global open-position counts.
- Do not save the preference across reloads.

## Verification

- Add a focused regression test for the default-on filter and its dust predicate.
- Build the frontend bundle so the production asset matches the JSX source.
- Exercise the toggle in the running NUI, saving the required before/after screenshot trail.
