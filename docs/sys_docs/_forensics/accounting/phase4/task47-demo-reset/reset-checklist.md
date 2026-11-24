# Task 4.7 Binance demo reset checkpoint

Status: **POST-RESET READ-ONLY PROOF COMPLETE — STOPPED BEFORE BACKUP, MIGRATION, OR DEPLOYMENT**.

## Immutable allocation packet

- S3, S4, S5, S6, and S8 are Futures: fixed capital `400 USDT` each, leverage ceiling `3x`, gross exposure ceiling `1200 USDT` each.
- S11 is Spot: fixed capital and inventory ceiling `400 USDT`; it is unleveraged.
- Total fixed strategy capital is `2400 USDT`; the remaining fresh signed balance belongs to HOUSE.
- A non-USDT Spot balance which is not selected by the operator for strategy trading is excluded from strategy capital and retained as `HOUSE/UNALLOCATED_ASSETS`. The default demo-account USDC balance therefore does not block this USDT-only reset. A future USDC strategy requires an explicit user-selected trading market and its own reviewed allocation contract.
- Existing sizing fractions, slot rules, quantity flooring, exits, and lower regime leverage remain unchanged.
- S6 and S8 reviewed schedules are A=`3x`, B=`3x`, C=`2x`, D=`1x`.
- S3: explicit deployment cap `<= 3x` must be proved before any signed configuration mutation.
- S4: explicit deployment cap `<= 3x` must be proved before any signed configuration mutation.
- S5: explicit deployment cap `<= 3x` must be proved before any signed configuration mutation.

## Mandatory stop conditions

Do not proceed if any one of these is true:

- the fresh signed balance is below `2400 USDT`;
- any Futures position is non-flat;
- any configured strategy-traded Spot asset is non-flat;
- an unselected Spot asset is assigned to strategy capital instead of `HOUSE/UNALLOCATED_ASSETS`; unselected non-USDT balances do not block the USDT-only reset;
- any open order exists;
- the Binance account namespace, pool or epoch identity differs from the reviewed reset packet;
- signed evidence is stale, missing, malformed, future-dated, or internally inconsistent;
- the exact target vector or version/hash differs from the reviewed six-strategy packet;
- the database backup, overlay backup, immutable image IDs, or rollback commands are missing;
- either accounting mode is not `off` before the reviewed restart sequence;
- any requested leverage exceeds `3x`, or S11 requests any leverage;
- a runtime file, container ID, image ID, or reviewed Git head changed after preparation.

Do not use a Binance withdrawal as a test. Do not place a probe order.

## Operator checkpoint

1. Keep all preparation artifacts offline and leave operational containers untouched.
2. Stop here and wait for the operator to confirm the Binance demo reset is complete.
3. Only after that confirmation, perform fresh signed **read-only** balance, position, and open-order proofs.
4. Report those proofs and request the next destructive/deployment checkpoint before backup, migration, overlay mutation, recreation, epoch activation, or mode changes.

No command in this packet authorizes the reset, migration, restart, observe/enforce activation, canary, or live order activity.
