"""Regression guard for F-007 SEC-005: no raw exception text in API responses.

This locks the fix structurally — a future edit that puts raw exception text in
a client-facing response (`HTTPException(... {e})`, `JSONResponse(...str(e)...)`,
or an `"error"` JSON field built from an exception) fails CI. The full
exception still goes to the server log; only the client-facing string is
constrained.

Scope: every module under `nui/manager/` (not just routers/) that can build an
HTTP response — the original SEC-005 leak escaped one layer down in
`docker_helpers.py`, outside a routers-only scan.

It is a static source scan on purpose (cheap, no live app/DB). It is a TRIPWIRE
for the conventional exception bindings (`e`/`exc`/`ex`/`err`), anchored on the
response constructors so it does NOT false-positive on legitimate server-side
sinks like `_audit_v3(detail=...)` or `_mgr.log.error(f"...{e}")`. It is not a
proof: a leak via an oddly-named binding or a value assigned a line earlier can
still slip it — those are caught by review, not this scan.
"""
from __future__ import annotations

import re
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
_MANAGER = _REPO / "nui" / "manager"

_EXC = r"(e|exc|ex|err)"
# Exception interpolated either as str(exc) or inside an f-string {exc...}.
_LEAK = rf"(str\(\s*{_EXC}\b|f['\"][^'\"]*\{{\s*{_EXC}\b)"

# Client-facing response constructors / fields. Anchoring on these is what lets
# us scan the whole package without flagging server-side audit/log sinks.
_FORBIDDEN = [
    re.compile(rf"HTTPException\s*\(.*{_LEAK}"),       # raise HTTPException(.. {e}) — positional OR detail=
    re.compile(rf"JSONResponse\s*\(.*{_LEAK}"),        # JSONResponse(content={... str(e) ...})
    re.compile(rf'"_?error"\s*:\s*{_LEAK}'),           # {"error": str(e)} / {"_error": f"..{e}"}
]


def _offending_lines(path: Path):
    out = []
    for i, line in enumerate(path.read_text().splitlines(), 1):
        stripped = line.strip()
        # Skip server-side log statements + comments — they SHOULD carry detail.
        if ".log." in stripped or stripped.startswith("#"):
            continue
        for pat in _FORBIDDEN:
            if pat.search(line):
                out.append((i, stripped))
                break
    return out


def test_no_raw_exception_in_manager_responses():
    offenders = {}
    for path in sorted(_MANAGER.rglob("*.py")):
        if path.name.startswith("test_"):
            continue
        bad = _offending_lines(path)
        if bad:
            offenders[str(path.relative_to(_REPO))] = bad
    assert not offenders, (
        "Raw exception text leaks into an HTTP response (F-007 SEC-005). Route "
        f"through nui.manager._http_errors instead. Offenders: {offenders}"
    )


def test_guard_detects_positional_detail():
    """The guard must catch the positional-detail form, not just detail=."""
    pat_hit = any(p.search('raise HTTPException(500, f"boom {e}")') for p in _FORBIDDEN)
    assert pat_hit
    pat_hit2 = any(p.search("raise HTTPException(500, str(exc))") for p in _FORBIDDEN)
    assert pat_hit2


def test_guard_ignores_server_side_sinks():
    """The guard must NOT flag audit-log / logger sinks that legitimately
    carry full detail."""
    # _audit_v3 audit-log field (server-side) — no response constructor on line.
    assert not any(p.search('self._audit_v3("x", detail=f"{type(exc).__name__}: {exc}")')
                   for p in _FORBIDDEN)
    # A log line is skipped by _offending_lines' `.log.` filter, tested via that.
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as fh:
        fh.write('        _mgr.log.error(f"query failed: {exc}")\n')
        name = fh.name
    assert _offending_lines(Path(name)) == []
