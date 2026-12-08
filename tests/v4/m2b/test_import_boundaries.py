from __future__ import annotations

import ast
from pathlib import Path


REPO = Path(__file__).resolve().parents[3]
VALIDATION = REPO / "ntv4" / "validation"
SOURCE_LOCK_VERIFIER = REPO / "scripts" / "verify-v4-source-lock.py"
ALLOWED_SPECIALIZATION_ROOTS = {
    VALIDATION / "adapters",
    VALIDATION / "providers",
}
FORBIDDEN_TEXT = {"S11", "BTC", "BINANCE", "USDT", "5m", "1h"}
FORBIDDEN_DURATIONS = {300_000_000_000, 3_600_000_000_000}


def _is_specialization(path: Path) -> bool:
    return any(path.is_relative_to(root) for root in ALLOWED_SPECIALIZATION_ROOTS)


def _generic_modules() -> tuple[Path, ...]:
    return tuple(
        path
        for path in sorted(VALIDATION.rglob("*.py"))
        if not _is_specialization(path)
    )


def test_generic_validation_modules_have_no_strategy_or_provider_literals() -> None:
    failures: list[str] = []
    for path in _generic_modules():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant):
                continue
            if type(node.value) is str:
                normalized = node.value.upper()
                for forbidden in FORBIDDEN_TEXT:
                    if forbidden.upper() in normalized:
                        failures.append(
                            f"{path.relative_to(REPO)}:{node.lineno}:{forbidden}"
                        )
            elif type(node.value) is int and node.value in FORBIDDEN_DURATIONS:
                failures.append(f"{path.relative_to(REPO)}:{node.lineno}:{node.value}")

    assert failures == []


def test_storage_arithmetic_has_no_provider_selection_or_plan_literals() -> None:
    generic_storage = (VALIDATION / "coverage.py", VALIDATION / "storage.py")
    forbidden_fragments = {
        "archivecadence",
        "binance",
        "btc",
        "checksum",
        "daily",
        "monthly",
        "s11",
        "usdt",
        "/data/spot/",
        "2025-",
        "2026-",
    }
    forbidden_integers = {
        155,
        156,
        300_000_000_000,
        3_600_000_000_000,
    }
    failures: list[str] = []

    for path in generic_storage:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module is not None:
                if "provider" in node.module.lower():
                    failures.append(
                        f"{path.relative_to(REPO)}:{node.lineno}:provider-import"
                    )
            if not isinstance(node, ast.Constant):
                continue
            if type(node.value) is str:
                normalized = node.value.lower()
                for forbidden in forbidden_fragments:
                    if forbidden in normalized:
                        failures.append(
                            f"{path.relative_to(REPO)}:{node.lineno}:{forbidden}"
                        )
            elif type(node.value) is int and node.value in forbidden_integers:
                failures.append(f"{path.relative_to(REPO)}:{node.lineno}:{node.value}")

    assert failures == []


def test_strategy_imports_exist_only_inside_adapter_modules() -> None:
    failures: list[str] = []
    for path in sorted(VALIDATION.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = tuple(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                modules = () if node.module is None else (node.module,)
            else:
                continue
            if any(
                module == "strategies" or module.startswith("strategies.")
                for module in modules
            ):
                if not path.is_relative_to(VALIDATION / "adapters"):
                    failures.append(f"{path.relative_to(REPO)}:{node.lineno}")

    assert failures == []


def test_generic_registry_does_not_import_or_branch_on_adapter_names() -> None:
    registry = VALIDATION / "registry.py"
    tree = ast.parse(registry.read_text(encoding="utf-8"), filename=str(registry))

    imported_modules = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }
    string_constants = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and type(node.value) is str
    }

    assert not any("adapter" in module for module in imported_modules)
    assert not any("synthetic" in value.lower() for value in string_constants)
    assert not any("s11" in value.lower() for value in string_constants)


def test_generic_source_lock_validation_path_has_no_adapter_defaults() -> None:
    tree = ast.parse(
        SOURCE_LOCK_VERIFIER.read_text(encoding="utf-8"),
        filename=str(SOURCE_LOCK_VERIFIER),
    )
    validation_functions = {
        "_execute_attested_adapter_contract",
        "_validate_validation_target",
        "_validate_validation_targets",
        "_verify_validation_target",
    }
    selected_nodes: list[ast.AST] = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in validation_functions
    ]
    selected_nodes.extend(
        node
        for node in tree.body
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        and any(
            isinstance(target, ast.Name) and target.id == "_ATTESTED_ADAPTER_RUNNER"
            for target in (
                node.targets if isinstance(node, ast.Assign) else (node.target,)
            )
        )
    )

    forbidden = {
        "s11",
        "5m",
        "1h",
        "g1_enabled",
        "g9_enabled",
        "initial_equity",
        "max_open_trades",
    }
    failures: list[str] = []
    for selected in selected_nodes:
        for node in ast.walk(selected):
            if not isinstance(node, ast.Constant) or type(node.value) is not str:
                continue
            normalized = node.value.lower()
            failures.extend(item for item in forbidden if item.lower() in normalized)

    runner = next(
        node.value.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "_ATTESTED_ADAPTER_RUNNER"
            for target in node.targets
        )
        and isinstance(node.value, ast.Constant)
        and type(node.value.value) is str
    )
    assert set(validation_functions).issubset(
        {
            node.name
            for node in selected_nodes
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
    )
    assert failures == []
    assert "build_attested_adapter_registry" in runner
    assert "target=target" in runner
    assert "source_files=source_files" in runner
