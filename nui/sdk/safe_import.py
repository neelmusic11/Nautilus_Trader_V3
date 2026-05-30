"""A3.T3 — central import helper that replaces multi-topology silent fallbacks.

Per `COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` §4.4.3 (AUD-048):
NT-V3 modules historically used `try/except ImportError: pass` (or chained
fallbacks) at 80+ sites because the same module is imported under three
deployment topologies:

  1. Container-package topology — `python -m nui.manager.manager` →
     `nui.manager` is a package → ``from .routers.admin import router``
     works.
  2. Container-script topology (legacy) — `python manager.py` →
     `manager.py` is `__main__` → bare ``from routers.admin import router``
     works.
  3. Bind-mount topology — strategy containers mount `./nui/sdk:/app/sdk:ro`
     → `from sdk.X import Y` (rather than `from nui.sdk.X import Y`).

Silent fallbacks hide real errors: a misnamed module path, a missing
dependency installed in one container image but not another, the
2026-05-26 P0 incident (ns4dca-ctl SDK silently unavailable for 35h).

This helper makes each multi-topology import explicit. Callers list the
canonical module path FIRST; legacy fallback paths come after as keyword
arg. On success, the resolved attribute is returned. On exhaustion, a
descriptive ImportError names every path tried — never silent.

Usage
-----

Single canonical path (modern containers post-PR #22 image-layout fix):

    from nui.safe_import import safe_import_from

    router = safe_import_from("nui.manager.routers.admin", "router")

Multi-topology fallback (still needed during PR #22 rollout):

    router = safe_import_from(
        "nui.manager.routers.admin",
        "router",
        fallbacks=("manager.routers.admin", "routers.admin"),
    )

Genuinely optional dependency (returns default if module absent):

    psycopg2 = safe_import_module("psycopg2", default=None)
    if psycopg2 is None:
        log.warning("psycopg2 unavailable; PG features disabled")

Acceptance criterion
--------------------

Per canonical §4.4.3: `grep -c "except ImportError"` ≤ 5 documented sites
with `# OK: import-tolerance:<reason>` annotations. After this helper
absorbs the multi-topology fallbacks, surviving sites are:

  1. This helper's own internal try/except (tagged below).
  2. Genuinely optional deps (psycopg2, optional analytics modules).
  3. NT-core `nautilus_trader.model` imports (3rd-party shape).
"""

from __future__ import annotations

import importlib
import logging
from typing import Any, Iterable

_log = logging.getLogger("nui.safe_import")

_RAISE = object()  # sentinel for "no default; raise on failure"


def safe_import_module(
    canonical: str,
    *,
    fallbacks: Iterable[str] = (),
    default: Any = _RAISE,
) -> Any:
    """Import a module by name, with explicit fallback chain.

    Parameters
    ----------
    canonical : str
        The primary (canonical) module path. Tried first. Modern container
        deployments should always resolve via this path.
    fallbacks : Iterable[str], optional
        Legacy paths to try if the canonical one fails. Used during
        rolling deploys when some containers still run the older
        topology (e.g. pre-PR #22 image-layout fix).
    default : Any, optional
        Returned if every path fails. If unset, raises ImportError naming
        every path attempted.

    Returns
    -------
    The imported module, or `default` if every path failed.

    Notes
    -----
    On fallback usage, logs at INFO so an operator can grep
    container logs to find which deployments still need to be upgraded
    to the canonical topology.
    """
    paths = [canonical, *fallbacks]
    last_exc: ImportError | None = None
    for i, path in enumerate(paths):
        try:
            module = importlib.import_module(path)
        except ImportError as exc:  # OK: import-tolerance:safe-import-helper-impl
            last_exc = exc
            continue
        if i > 0:
            _log.info(
                "[safe_import] resolved %s via legacy path %r (canonical %r failed); "
                "container topology should be upgraded",
                canonical,
                path,
                canonical,
            )
        return module

    if default is not _RAISE:
        return default

    raise ImportError(
        f"safe_import_module: failed to import {canonical!r} "
        f"(also tried {list(fallbacks)!r}); "
        f"last error: {last_exc!r}"
    )


def safe_import_from(
    canonical: str,
    name: str,
    *,
    fallbacks: Iterable[str] = (),
    default: Any = _RAISE,
) -> Any:
    """Import a specific attribute from a module, with fallback chain.

    Behavior mirrors ``safe_import_module`` but additionally extracts the
    named attribute from the resolved module. Use for ``from X import Y``
    patterns. For ``import X`` patterns use ``safe_import_module``.

    Parameters
    ----------
    canonical : str
        Primary module path. Tried first.
    name : str
        Attribute name to extract from the resolved module.
    fallbacks : Iterable[str], optional
        Legacy module paths to try if the canonical one fails.
    default : Any, optional
        Returned if every path fails OR the module loads but doesn't
        contain `name`. If unset, raises ImportError.

    Raises
    ------
    ImportError
        If every path fails AND no default is set. Message names every
        path tried plus the missing attribute name.
    """
    paths = [canonical, *fallbacks]
    last_exc: Exception | None = None
    for i, path in enumerate(paths):
        try:
            module = importlib.import_module(path)
        except ImportError as exc:  # OK: import-tolerance:safe-import-helper-impl
            last_exc = exc
            continue
        try:
            attr = getattr(module, name)
        except AttributeError as exc:
            last_exc = exc
            continue
        if i > 0:
            _log.info(
                "[safe_import] resolved %s:%s via legacy path %r "
                "(canonical %r failed); container topology should be upgraded",
                canonical,
                name,
                path,
                canonical,
            )
        return attr

    if default is not _RAISE:
        return default

    raise ImportError(
        f"safe_import_from: failed to import {name!r} from {canonical!r} "
        f"(also tried {list(fallbacks)!r}); "
        f"last error: {last_exc!r}"
    )


def safe_import_names(
    canonical: str,
    names: Iterable[str],
    *,
    fallbacks: Iterable[str] = (),
) -> dict[str, Any]:
    """Import multiple attributes from one module in a single call.

    Use for ``from X import Y, Z, W`` patterns where Y/Z/W all come from
    the same module. Equivalent to N calls to ``safe_import_from`` but
    only imports the module once.

    Parameters
    ----------
    canonical : str
        Primary module path.
    names : Iterable[str]
        Attribute names to extract.
    fallbacks : Iterable[str], optional
        Legacy paths to try if canonical fails.

    Returns
    -------
    dict mapping each name to its resolved attribute.

    Raises
    ------
    ImportError
        If every module path fails. Module-not-found is fatal here —
        unlike safe_import_from this helper doesn't support default-when-
        missing because the caller usually destructures into N names and
        a partial set would just defer the AttributeError.
    """
    paths = [canonical, *fallbacks]
    last_exc: Exception | None = None
    for i, path in enumerate(paths):
        try:
            module = importlib.import_module(path)
        except ImportError as exc:  # OK: import-tolerance:safe-import-helper-impl
            last_exc = exc
            continue
        result: dict[str, Any] = {}
        for n in names:
            result[n] = getattr(module, n)  # may raise AttributeError loudly
        if i > 0:
            _log.info(
                "[safe_import] resolved %s names %r via legacy path %r "
                "(canonical %r failed); container topology should be upgraded",
                canonical,
                list(names),
                path,
                canonical,
            )
        return result

    raise ImportError(
        f"safe_import_names: failed to import any of {list(names)!r} "
        f"from {canonical!r} (also tried {list(fallbacks)!r}); "
        f"last error: {last_exc!r}"
    )
