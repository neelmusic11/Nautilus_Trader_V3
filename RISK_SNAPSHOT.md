# Risk Snapshot

## Risk Classification

- Level: critical
- Reason: Changes affect live order lifecycle behavior for automated futures strategies.

## Primary Risk Areas

- Production impact: Incorrect close selection can close another strategy's position or leave a stale local position repeatedly retrying exits.
- Data or schema risk: `live_trades` rows may not match venue truth for rejected reduce-only exits.
- Deployment/runtime risk: Rebuild/restart can interrupt live strategy subscriptions and reconciliation.
- Security or secrets risk: No secrets should be printed or committed; venue checks must use existing runtime containers/env only.
- User-facing regression risk: Operator docs and UI lifecycle projections can mislead operators if rejection/close states are not accurate.

## Required Controls

- Planning required: yes
- Tests required: yes, including failing regression tests before code changes
- Runtime verification required: yes, through logs, container health, and Postgres state
- Deployment verification required: yes, before declaring success
- Independent review required: recommended before final live restart if available

## Known Unknowns

- Unknown 1: Venue position truth for the symbols whose reduce-only exits were rejected.
- Unknown 2: Whether the current Binance adapter version can ever safely unsubscribe mark-price streams, or whether they must remain subscribed until restart.

## Stop Conditions

- Condition 1: Any test or syntax check fails after implementation.
- Condition 2: Venue truth disagrees with the intended SQL reconciliation plan.
