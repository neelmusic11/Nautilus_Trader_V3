"""P2/P3 polish batch — main-branch gates only.

Bundles two findings from `PR_STACK_REVIEW_2026_05_28.md` that land on
`main` directly:

  * **P3 #30** — strategy_id whitespace/case normalisation. Closed
    non-destructively by documenting the design intent in the
    `_check_strategy_exists` docstring (no behaviour change; the FPath
    regex already blocks whitespace, case is intentionally significant).
  * **P3 #33** — `signing.py` docstring still mentioned 5000 ms
    recvWindow even though `_DEFAULT_RECV_WINDOW_MS` was bumped to
    10000 ms on 2026-05-04.

The carved-router findings (P2 #21, P3 #31, P3 #32) land as incremental
commits on the open PR branches (#8, #11) rather than on main.

The P2 #29 docstring lands on the β branch (PR #18).

Source-grep / regex assertions over the canonical files. No PG / FastAPI
runtime required.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
MANAGER_PY = REPO_ROOT / "nui" / "manager" / "manager.py"
SIGNING_PY = REPO_ROOT / "strategy_actor" / "shared" / "signing.py"

# P3 #33 gates target strategy_actor/shared/signing.py — a file deleted by
# A2.T1 orphan-tree deletion (commit 022a98a, lands via PR #5). Skip the
# signing.py-specific gates when the file is absent so this test stays
# green on post-A2.T1 main. The P3 #30 gate (manager.py docstring) is
# unaffected and always runs.
_SIGNING_PRESENT = SIGNING_PY.is_file()
_skip_if_no_signing = pytest.mark.skipif(
    not _SIGNING_PRESENT,
    reason="strategy_actor/shared/signing.py was deleted by A2.T1 orphan-tree cleanup "
           "(PR #5 commit 022a98a). P3 #33's docstring rationale was relevant only "
           "while signing.py existed; the deletion supersedes the fix.",
)


def _read(p: Path) -> str:
    return p.read_text()


# ─────────────────────────────────────────────────────────────────────────────
# P3 #30 — design intent documented on _check_strategy_exists
# ─────────────────────────────────────────────────────────────────────────────

def test_p30_check_strategy_exists_documents_case_sensitivity():
    """The docstring on `_check_strategy_exists` must explain why case-
    folding is intentionally NOT performed. Closes finding #30 without
    changing runtime behaviour."""
    text = _read(MANAGER_PY)
    # Walk forward from the function header. The signature contains nested
    # parens (`Annotated[str, FPath(pattern=r"...")]`) so a naive `\):`
    # match would land in the wrong place — anchor on `-> str:` instead,
    # which appears exactly once in this function's signature.
    m = re.search(
        r'^def\s+_check_strategy_exists\s*\(.*?->\s*str\s*:\s*\n\s*"""(.+?)"""',
        text,
        re.DOTALL | re.MULTILINE,
    )
    assert m, "_check_strategy_exists docstring not found"
    docstring = m.group(1)
    assert re.search(r"finding\s*#30", docstring, re.IGNORECASE), (
        "_check_strategy_exists docstring must reference P3 finding #30 "
        "so future maintainers can find the rationale."
    )
    assert "case" in docstring.lower(), (
        "_check_strategy_exists docstring must explain the case-sensitivity "
        "design intent (P3 #30): case is significant by design; case-folding "
        "would mask sid typos."
    )


# ─────────────────────────────────────────────────────────────────────────────
# P3 #33 — signing.py docstring matches the actual default
# ─────────────────────────────────────────────────────────────────────────────

@_skip_if_no_signing
def test_p33_module_docstring_references_actual_default():
    """The module docstring previously said `Recv window default is
    5000 ms`. Post-2026-05-04 the actual default is 10000 ms (see the
    `_DEFAULT_RECV_WINDOW_MS` constant). The module docstring must either
    name the constant or reference 10000 ms explicitly."""
    text = _read(SIGNING_PY)
    head = "\n".join(text.splitlines()[:50])  # first 50 lines = module docstring + imports
    assert re.search(
        r"_DEFAULT_RECV_WINDOW_MS|10000\s*ms",
        head,
    ), (
        "signing.py module docstring still claims 5000 ms default. The "
        "actual default is _DEFAULT_RECV_WINDOW_MS = 10000 ms (bumped "
        "2026-05-04 after -1021 incident). Update the docstring."
    )


@_skip_if_no_signing
def test_p33_sign_query_docstring_references_actual_default():
    """The `sign_query` step-3 line previously said `Populates recvWindow
    with 5000 ms if absent`. Must now name `_DEFAULT_RECV_WINDOW_MS` or
    cite 10000 ms."""
    text = _read(SIGNING_PY)
    # Extract sign_query docstring specifically.
    m = re.search(
        r'def\s+sign_query\s*\([^)]*\)[^"]*"""(.+?)"""',
        text,
        re.DOTALL,
    )
    assert m, "sign_query docstring not found in signing.py"
    body = m.group(1)
    # Search for either the constant name or the canonical value.
    assert re.search(r"_DEFAULT_RECV_WINDOW_MS|10000\s*ms", body), (
        "sign_query docstring step 3 still cites 5000 ms. The function "
        "actually populates _DEFAULT_RECV_WINDOW_MS (10000 ms). Sync the "
        "docstring with the code."
    )


@_skip_if_no_signing
def test_p33_no_stale_5000ms_recvwindow_claims():
    """Negative gate: zero occurrences of the literal phrase '5000 ms'
    in `signing.py` outside the historical-note context.

    The constant comment on line 37 mentions '5000ms' (no space) as
    historical context — that's allowed and important. The docstring
    claims '5000 ms' (with space) as the current default — that's the
    bug. We allow '5000ms' (no space), forbid '5000 ms' (with space).
    """
    text = _read(SIGNING_PY)
    matches = re.findall(r"5000\s+ms", text)
    assert not matches, (
        f"signing.py still contains {len(matches)} occurrence(s) of the "
        "literal '5000 ms'. Replace with `_DEFAULT_RECV_WINDOW_MS` or "
        "'10000 ms'."
    )
