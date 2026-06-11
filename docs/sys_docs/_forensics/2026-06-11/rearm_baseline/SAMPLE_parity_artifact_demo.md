# Parity artifact — demo-self-parity (PASS ✅)

- **Schema:** `ntv3.parity_artifact.v1`
- **Data range:** 2 symbols x 3 days x 5m (synthetic catalog tests/migration/data)
- **Command:** `ParityRunner(DemoParityStrategy) x2 -> assert_ld22_equality`
- **LD-22 tolerance:** 1.0 bp
- **Result:** PASS ✅

| metric | v1 | v2 | match / drift |
|---|---|---|---|
| gate decisions | 1728 | 1728 | True |
| entry events | 0 | 0 | True |
| exit events | 0 | 0 | True |
| realised PnL | 0.00000000 | 0.00000000 | 0.00000000 |
| equity | 400.00000000 | 400.00000000 | 0.0000 bp |
