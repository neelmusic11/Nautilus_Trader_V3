"""ntv3 — operator CLI for the NT-V3 trading platform.

Per canonical plan §5.1.2 (B.1.T2). Subcommands:
  strategy new <alias>      — scaffold a new strategy from a template
  strategy validate <alias> — run the 6 authoring checks
  strategy deploy <alias>   — bake the runtime overlay + restart container

Usage from a clone of NT-V3:
    python3 -m ntv3 strategy new --template demo --alias my_strat --slot S99
    python3 -m ntv3 strategy validate my_strat
    python3 -m ntv3 strategy deploy my_strat

The package is invokable as a module (`python3 -m ntv3`) without
`pip install`. A future PR can add a console_scripts entry point and
the typer dependency for prettier UX; this MVP uses argparse so it
runs unchanged on any stdlib Python 3.10+.

This is the B.1.T2 MVP. As of this commit:
  - `strategy new`       — fully implemented
  - `strategy validate`  — stub (raises NotImplementedError); lands in B1.T2.b
  - `strategy deploy`    — stub (raises NotImplementedError); lands in B1.T2.c
"""

__version__ = "0.1.0"
