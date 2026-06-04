"""Unit test for the per-strategy parity test template.

Verifies the template's ``_check_placeholders`` function fails loudly when
any of the five placeholders is left as ``None``. The template itself
isn't pytest-collected (``.template`` extension), so we load it via
``importlib`` and exercise it directly.
"""
from __future__ import annotations

import importlib.util
import sys
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

_TEMPLATE_PATH = Path(__file__).resolve().parent / "test_strategy_parity_template.py.template"
_TEMPLATE_MODULE_NAME = "tests.migration._template_under_test"


def _load_template():
    """Load the .template file as a transient module.

    The ``.template`` extension prevents importlib from inferring a loader,
    so we supply ``SourceFileLoader`` explicitly. The loaded module is
    inserted into ``sys.modules`` so its own ``import`` statements resolve
    relative imports correctly; the caller is responsible for popping it
    on teardown (handled in the test).
    """
    loader = SourceFileLoader(_TEMPLATE_MODULE_NAME, str(_TEMPLATE_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None, f"importlib could not build spec for {_TEMPLATE_PATH}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


def test_template_file_exists() -> None:
    assert _TEMPLATE_PATH.exists(), (
        f"Template file is missing: {_TEMPLATE_PATH}. The per-strategy "
        "parity test template is the copy-target for every B.2 / B.3 / "
        "D.0.2 migration PR; losing it breaks the migration suite."
    )


def test_template_placeholders_loud_fail() -> None:
    """All five placeholders are None by default → _check_placeholders raises."""
    try:
        module = _load_template()

        # Sanity-check placeholders are present + None in the unmodified template.
        for name in (
            "STRATEGY_V1",
            "STRATEGY_V2",
            "STRATEGY_CONFIG_V1",
            "STRATEGY_CONFIG_V2",
            "CATALOG_PATH",
        ):
            assert hasattr(module, name), f"Template missing placeholder {name}"
            assert getattr(module, name) is None, (
                f"Template placeholder {name} should default to None — got "
                f"{getattr(module, name)!r}. Reverting accidental population is "
                "required so each copy starts clean."
            )

        with pytest.raises(AssertionError) as excinfo:
            module._check_placeholders()
        msg = str(excinfo.value)
        for name in (
            "STRATEGY_V1",
            "STRATEGY_V2",
            "STRATEGY_CONFIG_V1",
            "STRATEGY_CONFIG_V2",
            "CATALOG_PATH",
        ):
            assert name in msg, (
                f"AssertionError did not name placeholder {name}: {msg}"
            )
        assert "skip" in msg.lower() and "xfail" in msg.lower(), (
            "Template's loud-fail message must call out the no-skip/xfail rule."
        )
    finally:
        # Don't pollute sys.modules across the test session; a future
        # test importing the same dotted name would otherwise see the
        # stale .template module.
        sys.modules.pop(_TEMPLATE_MODULE_NAME, None)
