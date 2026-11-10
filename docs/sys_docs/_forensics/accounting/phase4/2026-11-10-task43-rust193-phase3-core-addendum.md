# Task 4.3 Rust 1.93.1 Phase 3 compiled-core addendum

Date: 2026-11-10 (Asia/Dubai)

This evidence-only addendum closes the durability gap in the Task 4.3 final release record. It
does not authorize or record a wheel rebuild, image build, signed Binance read, database change,
deployment, restart, mode change, order, cancellation, position closure, or canary action.

## Immutable artifact and source identity

- audited artifact source commit: `354b7338dd76ff34ff1953f39e3b09437f589db7`
- evidence rerun source head: `74dd22178c45c48dc89431f85c6bc6845960eff4`
- immutable image: `nt-v3-accounting-task43@sha256:7a3b91edc2109dc6c7c010f4197a285cc4fdecfbea8966544f7fab8df3fa0c12`
- image revision label: `354b7338dd76ff34ff1953f39e3b09437f589db7`
- image source label: `accounting-phase4-task43`
- image build mode: `release-wheel`
- clean input-tree SHA-256 label: `f13e47fd6d0c92e914c4af7fddec6ea48983a812bf90a3f3d41ca41eb22265dc`
- materials SHA-256 label: `d1b66327da56a278f2e21783d181bbc7edb7a755b5f55a969de67b1f0d27981b`
- wheel SHA-256 label: `d3d83d227f011c657e1bcfb2d548e075fad2403648bb0571a1de7692441b2272`

Only documentation changed between the artifact source commit and the evidence rerun head. The
container was addressed by immutable digest and removed automatically after the read-only test.

## Exact command

```sh
docker run --rm --user 0 \
  --volume /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration:/work:ro \
  --volume /home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration/nautilus_core/tests:/opt/ntv3-venv/lib/python3.12/site-packages/tests:ro \
  --workdir /tmp \
  --entrypoint /bin/sh \
  nt-v3-accounting-task43@sha256:7a3b91edc2109dc6c7c010f4197a285cc4fdecfbea8966544f7fab8df3fa0c12 \
  -c 'set -eu
grep -E "^(rustc |release: |cargo )" /opt/ntv3-build/ntcore-build-materials.txt
python -m pip install --quiet "pytest>=7.4.4,<8.0.0" pytest-asyncio==0.23.8 pytest-timeout "pytest-mock>=3.15.1,<4.0.0" "aiohttp>=3.13.3,<4.0.0" "pytest-aiohttp>=1.1.0,<2.0.0"
set +e
python -m pytest -q --disable-warnings -p no:cacheprovider --import-mode=importlib \
  /opt/ntv3-venv/lib/python3.12/site-packages/tests/unit_tests/execution/test_engine.py \
  /opt/ntv3-venv/lib/python3.12/site-packages/tests/unit_tests/live/test_execution_engine.py \
  /opt/ntv3-venv/lib/python3.12/site-packages/tests/integration_tests/adapters/binance/test_parsing_common.py \
  /opt/ntv3-venv/lib/python3.12/site-packages/tests/integration_tests/adapters/binance/test_parsing_ws.py \
  /opt/ntv3-venv/lib/python3.12/site-packages/tests/integration_tests/adapters/binance/test_execution_futures.py \
  >/tmp/pytest.out 2>&1
status=$?
set -e
tail -n 4 /tmp/pytest.out
echo "exit_status=$status"
exit "$status"'
```

The repository and installed test mounts were read-only. Tests ran from `/tmp` with
`--import-mode=importlib` against the installed release wheel and compiled extensions.

## Exact output

```text
rustc 1.93.1 (01f6ddf75 2026-02-11)
release: 1.93.1
cargo 1.93.1 (083ac5135 2025-12-15)
........................................................................ [ 83%]
........................................................................ [ 99%]
.                                                                        [100%]
433 passed, 145 warnings in 4.27s
exit_status=0
```

The warnings are the previously characterized Nautilus test warnings; they were disabled in the
display but included in pytest's summary count. No disposable container remained after exit.
