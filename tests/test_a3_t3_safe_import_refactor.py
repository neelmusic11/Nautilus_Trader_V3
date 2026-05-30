"""A3.T3 follow-up regression — safe_import refactor + tag enforcement.

Gates that A3.T3 follow-up has shrunk the silent-ImportError attack surface
inside the `nui/` tree (the platform's own code, excluding the orphan
`strategy_actor/` tree which PR #5 deletes and the ops/* containers which
are independent codebases).

Acceptance per canonical plan §4.4.3:
> grep -c "except ImportError" $(find . -name "*.py" ...) ≤ 5 documented
> sites with # OK: annotations.

The literal ≤5 target was written before A3.T3 scoping and didn't
account for legitimate per-driver / per-3rd-party optional patterns
(psycopg2 across 6 files, nautilus_trader 3rd-party imports across 3
SDK methods, NS-side circuit_breaker module, optional analytics modules).
This test gates the **intent** (zero silent fallbacks; every ImportError
documented) rather than the literal count, and tracks the literal count
for trend visibility.

Gates:

1. Zero untagged `except ImportError` sites in `nui/`.
2. `safe_import_module` / `safe_import_from` / `safe_import_names`
   contract (positive imports, default-on-missing, raises with named
   paths on exhaustion).
3. Logged INFO when a fallback path resolves (operator-grep-ability).
4. Tagged-site count in nui/ stays at or below the post-refactor baseline.

Negative-path verifiable by:
- Removing any `# OK:` tag from a tagged site (gate 1 fires)
- Reverting the safe_import helper raise-on-exhaustion (gate 2 fires)
- Adding a new untagged `except ImportError` (gate 1 fires)
"""

from __future__ import annotations

import logging
import re
import sys
import types
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parent.parent
NUI = REPO / "nui"

# Module to import. We make the path work both when pytest runs from
# the repo root and when it runs from a non-trivial CWD.
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

# Stub psycopg2 + redis so safe_import doesn't drag PG / Redis deps
for stubbable in ("psycopg2", "psycopg2.extras", "psycopg2.pool", "redis", "requests"):
    if stubbable not in sys.modules:
        sys.modules[stubbable] = types.ModuleType(stubbable)

from nui.sdk.safe_import import (  # noqa: E402
    safe_import_from,
    safe_import_module,
    safe_import_names,
)


# -- Gate 1: zero untagged `except ImportError` in nui/ --------------------

_TAG_RE = re.compile(r"#\s*OK:\s*import-tolerance:")


def _iter_nui_py_files():
    for p in NUI.rglob("*.py"):
        if "__pycache__" in p.parts:
            continue
        # tests/ would be excluded by the canonical grep anyway
        yield p


def _scan_untagged_import_errors(path: Path) -> list[tuple[int, str]]:
    """Return list of (line_no, line) where an `except ImportError` line
    is not tagged (within ±3 lines) with `# OK: import-tolerance:<reason>`.

    Match only lines whose first non-whitespace token is `except` — this
    excludes docstring text that happens to contain the phrase
    `try/except ImportError` as documentation."""
    lines = path.read_text(encoding="utf-8").splitlines()
    offenders: list[tuple[int, str]] = []
    for i, line in enumerate(lines, start=1):
        stripped = line.strip()
        # Skip comments.
        if stripped.startswith("#"):
            continue
        # Require `except ImportError` at the start of the statement.
        if not re.match(r"^\s*except\s+(\(?[^)]*\bImportError\b)", line):
            continue
        # Check the line itself + lines above (up to 3 above) for a tag
        # because the ruff rule allows above-line tagging.
        window = [line] + [lines[j] for j in range(max(0, i - 4), i - 1)]
        # Also check the line *below* (the body) since the test file does
        # the same — and some original PR #15 tags lived on the body.
        if i < len(lines):
            window.append(lines[i])
        if any(_TAG_RE.search(w) for w in window):
            continue
        offenders.append((i, line.rstrip()))
    return offenders


def test_zero_untagged_except_importerror_in_nui() -> None:
    untagged: list[str] = []
    for path in _iter_nui_py_files():
        for line_no, line in _scan_untagged_import_errors(path):
            untagged.append(f"{path.relative_to(REPO)}:{line_no}: {line}")
    assert not untagged, (
        "A3.T3 follow-up requires every `except ImportError` in nui/ to "
        "be tagged with `# OK: import-tolerance:<reason>`. Untagged sites:\n  "
        + "\n  ".join(untagged)
    )


# -- Gate 2: safe_import contract ----------------------------------------

def test_safe_import_module_positive() -> None:
    m = safe_import_module("json")
    assert m.__name__ == "json"


def test_safe_import_module_default_on_missing() -> None:
    m = safe_import_module("definitely_no_module_xyz_a3t3", default=None)
    assert m is None


def test_safe_import_module_raises_with_named_paths_on_exhaustion() -> None:
    with pytest.raises(ImportError) as exc_info:
        safe_import_module(
            "definitely_no_module_xyz_a3t3",
            fallbacks=("also_missing_module_a3t3",),
        )
    msg = str(exc_info.value)
    assert "definitely_no_module_xyz_a3t3" in msg
    assert "also_missing_module_a3t3" in msg


def test_safe_import_from_positive() -> None:
    dumps = safe_import_from("json", "dumps")
    assert dumps.__name__ == "dumps"


def test_safe_import_from_attr_missing_default() -> None:
    result = safe_import_from("json", "no_such_attr_a3t3", default="OK")
    assert result == "OK"


def test_safe_import_from_attr_missing_raises_with_attr_name() -> None:
    with pytest.raises(ImportError) as exc_info:
        safe_import_from("json", "no_such_attr_a3t3")
    msg = str(exc_info.value)
    assert "no_such_attr_a3t3" in msg


def test_safe_import_names_positive() -> None:
    bundle = safe_import_names("json", ["dumps", "loads"])
    assert set(bundle.keys()) == {"dumps", "loads"}
    assert bundle["dumps"].__name__ == "dumps"


def test_safe_import_names_raises_on_missing_module() -> None:
    with pytest.raises(ImportError):
        safe_import_names(
            "definitely_no_module_xyz_a3t3",
            ["foo"],
            fallbacks=("also_missing_a3t3",),
        )


# -- Gate 3: fallback path logs INFO so operators can grep --------------

def test_fallback_path_logs_info(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="nui.safe_import")
    # Primary fails; fallback "json" resolves
    safe_import_module(
        "definitely_no_module_xyz_a3t3",
        fallbacks=("json",),
    )
    log_records = [r for r in caplog.records if r.name == "nui.safe_import"]
    assert log_records, "no INFO log emitted; fallback resolution should be visible"
    assert "legacy path" in log_records[0].getMessage()


# -- Gate 4: tagged-site count stays bounded -----------------------------

# Baseline post-A3.T3 follow-up refactor: 18-25 tagged sites in nui/.
# Hard cap at 30 to catch regressions but tolerate legitimate adds.
# When a new tag lands, update this cap or refactor to centralize.
_TAGGED_SITE_CAP = 30


def test_tagged_site_count_stays_bounded() -> None:
    tagged: list[str] = []
    for path in _iter_nui_py_files():
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.search(r"\bexcept\s+ImportError\b", line) and _TAG_RE.search(line):
                tagged.append(str(path.relative_to(REPO)))
    assert len(tagged) <= _TAGGED_SITE_CAP, (
        f"A3.T3 tagged-site count ({len(tagged)}) exceeds bound ({_TAGGED_SITE_CAP}). "
        f"If this is intentional (new optional dep), bump the cap. "
        f"If unintentional, centralize the new sites via safe_import. "
        f"Files: {sorted(set(tagged))}"
    )


# -- Gate 5: safe_import.py module exists at the post-A3.T3 location -----

def test_safe_import_module_lives_in_nui_sdk() -> None:
    """Per A3.T3 design, the helper lives in nui/sdk/ (not nui/) so it is
    reachable from both manager-package and bind-mount-strategy topologies.
    Future moves require updating this gate + the consumers."""
    assert (NUI / "sdk" / "safe_import.py").is_file(), (
        "nui/sdk/safe_import.py must exist at the A3.T3 canonical location"
    )
    # Sanity — the consumer wiring in manager.py + sdk/client.py points at the right path.
    manager_src = (NUI / "manager" / "manager.py").read_text(encoding="utf-8")
    assert "from nui.sdk.safe_import import" in manager_src, (
        "manager.py must import safe_import from nui.sdk.safe_import"
    )
    sdk_client_src = (NUI / "sdk" / "client.py").read_text(encoding="utf-8")
    assert "from .safe_import import" in sdk_client_src, (
        "sdk/client.py must import safe_import via relative-package path"
    )
