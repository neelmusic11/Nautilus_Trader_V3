"""Behavioural tests for `ntv3 strategy logs` (BP-001 read-only log tail).

Drives the real CLI dispatcher against a temp <root>/logs/<alias>/ tree.
"""
from __future__ import annotations

from pathlib import Path

from ntv3.cli import main


def _mk_logs(tmp_path: Path, alias: str, name: str, lines) -> Path:
    d = tmp_path / "logs" / alias
    d.mkdir(parents=True)
    (d / name).write_text("\n".join(lines) + "\n")
    return tmp_path


def test_logs_tails_default(tmp_path, capsys):
    root = _mk_logs(tmp_path, "at-v11-ho", "strategy.log",
                    [f"line {i}" for i in range(200)])
    rc = main(["strategy", "logs", "at-v11-ho", "--root", str(root)])
    out = capsys.readouterr().out
    assert rc == 0
    # default 50 lines → last is 199, line 149 present, line 100 not.
    assert "line 199" in out
    assert "line 150" in out
    assert "line 149" not in out
    assert "line 100" not in out


def test_logs_respects_n(tmp_path, capsys):
    root = _mk_logs(tmp_path, "at-v11-ho", "strategy.log",
                    [f"line {i}" for i in range(20)])
    rc = main(["strategy", "logs", "at-v11-ho", "-n", "5", "--root", str(root)])
    out = capsys.readouterr().out.strip().splitlines()
    assert rc == 0
    assert out == ["line 15", "line 16", "line 17", "line 18", "line 19"]


def test_logs_prefers_strategy_log(tmp_path, capsys):
    d = tmp_path / "logs" / "at-v11-ho"
    d.mkdir(parents=True)
    (d / "strategy.log").write_text("CANONICAL\n")
    (d / "other.log").write_text("OTHER\n")
    main(["strategy", "logs", "at-v11-ho", "--root", str(tmp_path)])
    out = capsys.readouterr().out
    assert "CANONICAL" in out and "OTHER" not in out


def test_logs_falls_back_to_newest_log(tmp_path, capsys):
    import os
    import time
    d = tmp_path / "logs" / "at-v11-ho"
    d.mkdir(parents=True)
    old = d / "a.log"
    new = d / "b.log"
    old.write_text("OLD\n")
    new.write_text("NEW\n")
    # Make `b.log` strictly newer.
    past = time.time() - 100
    os.utime(old, (past, past))
    main(["strategy", "logs", "at-v11-ho", "--root", str(tmp_path)])
    out = capsys.readouterr().out
    assert "NEW" in out and "OLD" not in out


def test_logs_missing_dir_is_user_error(tmp_path, capsys):
    (tmp_path / "logs").mkdir()
    rc = main(["strategy", "logs", "ghost", "--root", str(tmp_path)])
    err = capsys.readouterr().err
    assert rc == 1
    assert "No log directory logs/ghost/" in err


def test_logs_no_logs_root_is_system_error(tmp_path, capsys):
    rc = main(["strategy", "logs", "any", "--root", str(tmp_path)])
    err = capsys.readouterr().err
    assert rc == 2
    assert "No logs/ directory" in err


def test_logs_empty_dir_is_user_error(tmp_path, capsys):
    (tmp_path / "logs" / "at-v11-ho").mkdir(parents=True)
    rc = main(["strategy", "logs", "at-v11-ho", "--root", str(tmp_path)])
    err = capsys.readouterr().err
    assert rc == 1
    assert "no log file yet" in err


def test_logs_is_read_only_no_subprocess(tmp_path, monkeypatch):
    """BP-001 contract: logs reads the host file directly — never shells out."""
    import subprocess

    def _boom(*a, **k):  # noqa: ANN001
        raise AssertionError("logs executed a subprocess — violates read-only contract")

    monkeypatch.setattr(subprocess, "run", _boom)
    monkeypatch.setattr(subprocess, "Popen", _boom)
    root = _mk_logs(tmp_path, "at-v11-ho", "strategy.log", ["hello"])
    assert main(["strategy", "logs", "at-v11-ho", "--root", str(root)]) == 0


# ---- security / edge regressions (audit L-1, L-2, A3, A4) -------------------

def test_logs_rejects_path_traversal_alias(tmp_path, capsys):
    """L-1: a `..` alias must be rejected, never read outside logs/."""
    # Plant a secret OUTSIDE the repo root; a traversal alias would reach it.
    secret = tmp_path.parent / "SECRET.txt"
    secret.write_text("TOP SECRET KEY MATERIAL\n")
    (tmp_path / "logs").mkdir()
    rc = main(["strategy", "logs", "../SECRET.txt", "--root", str(tmp_path)])
    captured = capsys.readouterr()
    assert rc == 1
    assert "not a valid strategy alias" in captured.err
    assert "SECRET" not in captured.out


def test_logs_rejects_absolute_and_slash_alias(tmp_path, capsys):
    (tmp_path / "logs").mkdir()
    for bad in ("/etc/passwd", "a/b", "..", "."):
        rc = main(["strategy", "logs", bad, "--root", str(tmp_path)])
        out = capsys.readouterr()
        assert rc == 1, bad
        assert "not a valid strategy alias" in out.err, bad


def test_logs_rejects_symlink_escape(tmp_path, capsys):
    """L-2: a symlink inside logs/<alias>/ pointing outside must not be read."""
    secret = tmp_path.parent / "private_key.pem"
    secret.write_text("-----BEGIN PRIVATE KEY-----\nLEAKED\n")
    d = tmp_path / "logs" / "at-v11-ho"
    d.mkdir(parents=True)
    (d / "strategy.log").symlink_to(secret)
    rc = main(["strategy", "logs", "at-v11-ho", "--root", str(tmp_path)])
    captured = capsys.readouterr()
    # The symlink is rejected; with no other file the dir reads as empty.
    assert "LEAKED" not in captured.out
    assert rc == 1
    assert "no log file yet" in captured.err


def test_logs_n_zero_prints_nothing(tmp_path, capsys):
    """A4: -n 0 must print zero lines, not silently fall back to 50."""
    root = _mk_logs(tmp_path, "at-v11-ho", "strategy.log",
                    [f"line {i}" for i in range(10)])
    rc = main(["strategy", "logs", "at-v11-ho", "-n", "0", "--root", str(root)])
    out = capsys.readouterr().out
    assert rc == 0
    assert out.strip() == ""


def test_logs_negative_n_is_user_error(tmp_path, capsys):
    root = _mk_logs(tmp_path, "at-v11-ho", "strategy.log", ["x"])
    rc = main(["strategy", "logs", "at-v11-ho", "-n", "-3", "--root", str(root)])
    err = capsys.readouterr().err
    assert rc == 1
    assert "zero or positive" in err


def test_tail_lines_does_not_oversplit_on_control_chars(tmp_path):
    """A3: form-feed / NEL inside a line must not be counted as a line break."""
    from ntv3.strategy.logs_strategies import _tail_lines
    f = tmp_path / "x.log"
    # Real newline structure is 3 lines; the first contains \x0c and \x85.
    f.write_bytes("A\x0cB\x85C\nD\nE\n".encode("utf-8"))
    assert _tail_lines(f, 2) == ["D", "E"]
    assert _tail_lines(f, 3) == ["A\x0cB\x85C", "D", "E"]


def test_tail_lines_no_trailing_newline(tmp_path):
    from ntv3.strategy.logs_strategies import _tail_lines
    f = tmp_path / "x.log"
    f.write_bytes(b"one\ntwo\nthree")  # no trailing \n
    assert _tail_lines(f, 2) == ["two", "three"]


def test_tail_lines_crlf(tmp_path):
    from ntv3.strategy.logs_strategies import _tail_lines
    f = tmp_path / "x.log"
    f.write_bytes(b"a\r\nb\r\nc\r\n")
    assert _tail_lines(f, 2) == ["b", "c"]


def test_follow_rejects_escaping_symlink_at_entry(tmp_path, capsys):
    """R2-01: _follow re-validates containment — an escaping symlink as the
    target must be refused before the streaming loop, not followed."""
    from ntv3.strategy.logs_strategies import _follow
    secret = tmp_path.parent / "secret_follow.pem"
    secret.write_text("PRIVATE\n")
    log_dir = tmp_path / "logs" / "at-v11-ho"
    log_dir.mkdir(parents=True)
    link = log_dir / "strategy.log"
    link.symlink_to(secret)
    rc = _follow(link, log_dir)
    captured = capsys.readouterr()
    assert rc == 1
    assert "points outside" in captured.err
    assert "PRIVATE" not in captured.out


def test_within_helper(tmp_path):
    from ntv3.strategy.logs_strategies import _within
    d = (tmp_path / "logs" / "a")
    d.mkdir(parents=True)
    inside = d / "f.log"
    inside.write_text("x")
    assert _within(inside, d.resolve())
    assert _within(d, d.resolve())
    assert not _within(tmp_path / "elsewhere.log", d.resolve())
