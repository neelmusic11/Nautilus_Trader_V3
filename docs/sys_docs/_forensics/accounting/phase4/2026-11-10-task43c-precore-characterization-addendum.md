# Phase 4 Task 4.3C pre-core characterization addendum

## Review finding addressed

The final specification review found an evidence-governance gap, not a code defect: the
pre-core characterization node had not been rerun and recorded against the immutable image
that remained locally available. This addendum closes only that gap. No script, test,
production code, dependency lock, wheel or image was changed or rebuilt.

## Exact immutable image and honest provenance

- Existing tag: `nt-v3-accounting-task43-precore:dbd0b657`
- Immutable repository digest and image ID:
  `sha256:14d599c3db671b7e02c6a9d389662337ef7a4f2cb4ea17691b6b2e875f44230d`
- `org.opencontainers.image.revision`:
  `dbd0b657b169a929c9b48dc7975ebea5720d4418`
- `org.opencontainers.image.source`:
  `accounting-phase4-task43-pre-core-dbd0b657-test-only-dirty`
- `ntv3.nt_core.build_mode`: `release-wheel`
- Image creation time: `2026-11-09T19:36:26.591931247+04:00`

The planned example tag `nt-v3-accounting-task43-base:c4b6250` was absent. Rebuilding or
retagging was outside this evidence-only correction and would have created false provenance.
The run therefore used the existing image by its immutable digest and records its actual
`dbd0b657` revision and explicit `test-only-dirty` source label without representing it as a
`c4b6250`-labelled artifact.

This is an equivalent-command deviation only. Git proves that the three installed adapter
source inputs exercised by the characterization boundary are byte-identical between reviewed
base `c4b6250c5f0e901cd2a6e5869c0b688ac5591ad3` and labelled image revision
`dbd0b657b169a929c9b48dc7975ebea5720d4418`:

| Path | `c4b6250` blob | `dbd0b657` blob |
| --- | --- | --- |
| `nautilus_core/nautilus_trader/adapters/binance/config.py` | `78fdb52dfdf30e71080cd2924ee4121a65246a7a` | `78fdb52dfdf30e71080cd2924ee4121a65246a7a` |
| `nautilus_core/nautilus_trader/adapters/binance/execution.py` | `30bf080405fa2499b3439e122a89523466fbfaee` | `30bf080405fa2499b3439e122a89523466fbfaee` |
| `nautilus_core/nautilus_trader/adapters/binance/futures/execution.py` | `3b1ffd66ad379c1c2b38d8eb0ef9ae862bb60310` | `3b1ffd66ad379c1c2b38d8eb0ef9ae862bb60310` |

`git diff --exit-code c4b6250... dbd0b657... --` over those three paths returned `0`.
This equality supports the adapter-code characterization; it does not relabel the image or
claim that all repository content at the two revisions is identical. The characterization test
was mounted read-only from the current reviewed Task 4.3 test tree, exactly as the plan mounts
the tests directory against the pre-core installed wheel.

## Exact command

The container started from `/tmp`, installed test-only dependencies ephemerally, asserted all
Python adapter origins were installed `site-packages` paths, asserted the messages module was
the compiled `.so`, and ran only the exact characterization node with importlib mode:

```bash
docker run --rm --user 0 \
  --volume "$PWD/nautilus_core/tests:/opt/ntv3-venv/lib/python3.12/site-packages/tests:ro" \
  --workdir /tmp \
  --entrypoint /bin/sh \
  nt-v3-accounting-task43-precore@sha256:14d599c3db671b7e02c6a9d389662337ef7a4f2cb4ea17691b6b2e875f44230d \
  -c '
python -m pip install --quiet "pytest>=7.4.4,<8.0.0" pytest-asyncio==0.23.8 pytest-timeout "pytest-mock>=3.15.1,<4.0.0" "aiohttp>=3.13.3,<4.0.0" "pytest-aiohttp>=1.1.0,<2.0.0"
python - <<"PY"
import nautilus_trader.adapters.binance.config as config
import nautilus_trader.adapters.binance.execution as common_execution
import nautilus_trader.adapters.binance.futures.execution as futures_execution
import nautilus_trader.execution.messages as messages

for module in (config, common_execution, futures_execution):
    assert "/site-packages/" in module.__file__, module.__file__
    assert "/work/" not in module.__file__, module.__file__
assert messages.__file__.endswith(".so"), messages.__file__
assert "/site-packages/" in messages.__file__, messages.__file__
assert "/work/" not in messages.__file__, messages.__file__
print(config.__file__)
print(common_execution.__file__)
print(futures_execution.__file__)
print(messages.__file__)
PY
exec python -m pytest -q -p no:cacheprovider --import-mode=importlib \
  /opt/ntv3-venv/lib/python3.12/site-packages/tests/integration_tests/adapters/binance/test_execution_futures.py::TestBinanceFuturesExecutionClient::test_reservation_params_reach_futures_submit_boundary
'
```

## Exact output

```text
/opt/ntv3-venv/lib/python3.12/site-packages/nautilus_trader/adapters/binance/config.py
/opt/ntv3-venv/lib/python3.12/site-packages/nautilus_trader/adapters/binance/execution.py
/opt/ntv3-venv/lib/python3.12/site-packages/nautilus_trader/adapters/binance/futures/execution.py
/opt/ntv3-venv/lib/python3.12/site-packages/nautilus_trader/execution/messages.cpython-312-x86_64-linux-gnu.so
.                                                                        [100%]
1 passed in 0.23s
```

Exit status was `0`. The ephemeral container was removed by `--rm`; no container for the image
remained afterward. A post-run image inspection returned the same digest and the same honest
source, revision and `release-wheel` labels. NT-V3 and Strategies tracked state were unchanged,
and all previously protected untracked forensic and test artifacts remained present. No
deployment, restart, signed read, backup, migration, reset, allocation, mode, order, cancellation,
position or canary action occurred.
