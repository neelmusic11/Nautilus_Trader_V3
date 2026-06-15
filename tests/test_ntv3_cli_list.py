"""Behavioural tests for `ntv3 strategy list` (BP-001 read-only inventory).

Drives the real CLI dispatcher (no subprocess) against a temp strategies.d/.
"""
from __future__ import annotations

import textwrap
from pathlib import Path

from ntv3.cli import main


def _overlay(strategy_id: str, config: str, container: str) -> str:
    return textwrap.dedent(f"""\
        services:
          {container.replace('nt-v3-', '')}:
            image: nt-v3-nautilus-runner:latest
            container_name: {container}
            command: >
              python -m run --config {config}
            labels:
              nautilus.strategy_id: "{strategy_id}"
    """)


def _write_root(tmp_path: Path) -> Path:
    d = tmp_path / "strategies.d"
    d.mkdir()
    (d / "at-v11-ho.yml").write_text(
        _overlay("at_v11_ho_binance_nt",
                 "/app/strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/at_v11_ho_nt_config.yaml",
                 "nt-v3-at-v11-ho"))
    (d / "s4-ralli-v1.yml").write_text(
        _overlay("s4_ralli_v1_binance_nt",
                 "/app/strategies/S4/S4_RalliV1_Binance/strategy_config.yaml",
                 "nt-v3-s4-ralli-v1"))
    return tmp_path


def test_list_enumerates_overlays(tmp_path, capsys):
    root = _write_root(tmp_path)
    rc = main(["strategy", "list", "--root", str(root)])
    out = capsys.readouterr().out
    assert rc == 0
    # both strategies surfaced, alias-sorted (at-v11-ho before s4-ralli-v1)
    assert "at-v11-ho" in out and "s4-ralli-v1" in out
    assert "at_v11_ho_binance_nt" in out
    assert "s4_ralli_v1_binance_nt" in out
    assert out.index("at-v11-ho") < out.index("s4-ralli-v1")
    assert "2 deployed strategy overlay(s)" in out


def test_list_extracts_config_path(tmp_path, capsys):
    root = _write_root(tmp_path)
    main(["strategy", "list", "--root", str(root)])
    out = capsys.readouterr().out
    assert "at_v11_ho_nt_config.yaml" in out


def test_list_missing_dir_is_system_error(tmp_path, capsys):
    rc = main(["strategy", "list", "--root", str(tmp_path)])  # no strategies.d
    err = capsys.readouterr().err
    assert rc == 2
    assert "No strategies.d/" in err


def test_list_empty_dir(tmp_path, capsys):
    (tmp_path / "strategies.d").mkdir()
    rc = main(["strategy", "list", "--root", str(tmp_path)])
    out = capsys.readouterr().out
    assert rc == 0
    assert "No deployed strategy overlays" in out


def test_list_skips_broken_overlay_without_crashing(tmp_path, capsys):
    root = _write_root(tmp_path)
    (root / "strategies.d" / "broken.yml").write_text("{ not: valid: yaml: [")
    rc = main(["strategy", "list", "--root", str(root)])
    captured = capsys.readouterr()
    assert rc == 0
    # the two good overlays still list; broken one noted on stderr, skipped
    assert "at-v11-ho" in captured.out and "s4-ralli-v1" in captured.out
    assert "broken.yml" in captured.err


def test_list_config_from_command_not_comment(tmp_path, capsys):
    """A5: a commented-out --config must not be reported instead of the real
    one in the service's command."""
    d = tmp_path / "strategies.d"
    d.mkdir()
    (d / "x.yml").write_text(textwrap.dedent("""\
        # old: python -m run --config /OLD/wrong.yaml
        services:
          x:
            container_name: nt-v3-x
            command: >
              python -m run --config /REAL/right.yaml
            labels:
              nautilus.strategy_id: "x_nt"
    """))
    main(["strategy", "list", "--root", str(tmp_path)])
    out = capsys.readouterr().out
    assert "/REAL/right.yaml" in out
    assert "/OLD/wrong.yaml" not in out


def test_list_no_command_does_not_pick_commented_config(tmp_path, capsys):
    """SF-3: a service with no command must render config '—', never scavenge a
    commented-out --config from the file."""
    d = tmp_path / "strategies.d"
    d.mkdir()
    (d / "x.yml").write_text(textwrap.dedent("""\
        # stale: --config /OLD/wrong.yaml
        services:
          x:
            container_name: nt-v3-x
            labels:
              nautilus.strategy_id: "x_nt"
    """))
    main(["strategy", "list", "--root", str(tmp_path)])
    out = capsys.readouterr().out
    assert "/OLD/wrong.yaml" not in out
    assert "—" in out  # config column empty


def test_list_warns_on_duplicate_container(tmp_path, capsys):
    """A8: two overlays declaring the same container_name are flagged."""
    d = tmp_path / "strategies.d"
    d.mkdir()
    (d / "a.yml").write_text(
        _overlay("a_nt", "/app/a.yaml", "nt-v3-shared"))
    (d / "b.yml").write_text(
        _overlay("b_nt", "/app/b.yaml", "nt-v3-shared"))
    rc = main(["strategy", "list", "--root", str(tmp_path)])
    captured = capsys.readouterr()
    assert rc == 0
    assert "nt-v3-shared" in captured.err
    assert "identical" in captured.err


def test_list_is_read_only_no_command_execution(tmp_path, capsys, monkeypatch):
    """BP-001 contract: list must not shell out. Fail if subprocess is used."""
    import subprocess
    def _boom(*a, **k):  # noqa: ANN001
        raise AssertionError("list executed a subprocess — violates read-only contract")
    monkeypatch.setattr(subprocess, "run", _boom)
    monkeypatch.setattr(subprocess, "Popen", _boom)
    root = _write_root(tmp_path)
    assert main(["strategy", "list", "--root", str(root)]) == 0
