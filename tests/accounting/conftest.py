import ast
from pathlib import Path
import re
import subprocess

import pytest


@pytest.fixture
def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def audit_hard_do_not_create_registry(root: Path) -> list[str]:
    """Return semantic duplicate-framework violations in runtime source."""
    violations: list[str] = []

    for path in _python_runtime_files(root):
        relative = path.relative_to(root).as_posix()
        source = path.read_text(errors="replace")
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError:
            tree = None
        names = (
            _python_defined_names(tree)
            if tree is not None
            else _cython_defined_names(source)
        )
        registry_names = (
            _python_registry_names(tree)
            if tree is not None
            else _cython_registry_names(source)
        )
        strings = _python_runtime_strings(tree) if tree is not None else []
        for name in names:
            compact = re.sub(r"[^a-z0-9]", "", name.lower())
            accounting_context = "accounting" in compact or "accounting" in relative
            if all(token in compact for token in ("external", "order", "claim")) and (
                name in registry_names or "registry" in compact or "ledger" in compact
            ):
                violations.append(f"external-order claim registry: {relative}:{name}")
            is_binance_execution_owner = (
                "binance" in compact
                and "client" in compact
                and any(token in compact for token in ("execution", "mutation"))
            )
            if is_binance_execution_owner and (
                "futures" in compact
                or relative.startswith("ops/accounting-coordinator/")
            ):
                if not _is_allowed_binance_mutation_owner(relative):
                    violations.append(
                        f"Binance Futures execution/mutation client: {relative}:{name}"
                    )
            capability = _python_duplicate_capability(compact, accounting_context)
            if capability and not _is_allowed_python_capability_owner(
                capability, relative
            ):
                violations.append(f"{capability}: {relative}:{name}")
            if compact.endswith(("eventbus", "notificationbus")):
                violations.append(f"notification/event bus: {relative}:{name}")
            if (
                tree is None
                and all(token in compact for token in ("accounting", "order"))
                and any(
                    marker in compact
                    for marker in ("command", "handler", "route", "endpoint")
                )
            ):
                violations.append(f"accounting-only order command: {relative}:{name}")

        if tree is not None:
            for owner in _python_contextual_external_order_registries(tree):
                violations.append(f"external-order claim registry: {relative}:{owner}")

            for owner in _accounting_command_owners(tree):
                violations.append(f"accounting-only order command: {relative}:{owner}")

            for method, route in _python_http_routes(tree):
                compact_route = _compact_identifier(route)
                route_owner = (relative, route)
                if method in {"post", "put", "patch", "delete"} and all(
                    token in compact_route for token in ("accounting", "order")
                ):
                    violations.append(
                        f"accounting-only order command: {relative}:route:{route}"
                    )
                if method == "get":
                    accounting_route_context = (
                        "accounting" in compact_route or "accounting" in relative
                    )
                    if accounting_route_context and "health" in compact_route:
                        violations.append(f"health endpoint: {relative}:route:{route}")
                    canonical_account_routes = {
                        (
                            "nui/manager/routers/diagnostics.py",
                            "/account-state",
                        ),
                        (
                            "nui/manager/routers/diagnostics.py",
                            "/api/v1/account-state",
                        ),
                        (
                            "nui/manager/routers/reports.py",
                            "/reports/capital-summary",
                        ),
                        (
                            "nui/manager/routers/reports.py",
                            "/api/v1/reports/capital-summary",
                        ),
                    }
                    is_account_read = any(
                        marker in compact_route
                        for marker in ("accountstate", "capitalsummary")
                    )
                    if is_account_read and route_owner not in canonical_account_routes:
                        violations.append(
                            f"account read endpoint: {relative}:route:{route}"
                        )

        joined_strings = " ".join(strings)
        if not _is_allowed_binance_mutation_owner(relative) and (
            any(
                re.search(
                    r"/fapi/(?:v\d+/)?(?:order|algoOrder)\b", value, re.IGNORECASE
                )
                for value in strings
            )
            or (
                relative.startswith("ops/accounting-coordinator/")
                and "/fapi/" in joined_strings
                and "order" in joined_strings.lower()
            )
        ):
            violations.append(f"Binance Futures execution/mutation client: {relative}")

        for target, constructor in (
            _python_constructed_owners(tree) if tree is not None else set()
        ):
            compact_constructor = re.sub(r"[^a-z0-9]", "", constructor.lower())
            if compact_constructor.endswith(
                ("eventbus", "notificationbus", "eventemitter")
            ):
                violations.append(f"notification/event bus: {relative}:{target}")

    allowed_ui_owners = {
        (
            "confirmation framework",
            "nui/manager/static/v3/components/v3_app.jsx",
            "ConfirmDialog",
        ),
        ("notification/event bus", "nui/manager/static/v3/data/nt_data.js", "NTBus"),
    }
    for path in _javascript_runtime_files(root):
        relative = path.relative_to(root).as_posix()
        source = _strip_javascript_comments(path.read_text(errors="replace"))
        for name in _javascript_defined_names(source):
            compact = re.sub(r"[^a-z0-9]", "", name.lower())
            categories: list[str] = []
            if ("account" in compact or "risk" in compact) and "store" in compact:
                categories.append("account/risk store")
            if ("account" in compact or "risk" in compact) and "dashboard" in compact:
                categories.append("account/risk dashboard")
            if ("account" in compact or "risk" in compact) and "poller" in compact:
                categories.append("account/risk poller")
            if (
                "account" in compact or "risk" in compact
            ) and "fetchwrapper" in compact:
                categories.append("account/risk fetch wrapper")
            if ("account" in compact or "risk" in compact) and "modal" in compact:
                categories.append("account/risk modal")
            if "riskcontrol" in compact:
                categories.append("account/risk control")
            if "confirmationframework" in compact or compact == "confirmdialog":
                categories.append("confirmation framework")
            if compact in {"ntbus", "eventbus", "notificationbus"} or compact.endswith(
                ("eventbus", "notificationbus")
            ):
                categories.append("notification/event bus")
            for category in categories:
                if (category, relative, name) not in allowed_ui_owners:
                    violations.append(f"{category}: {relative}:{name}")
        for name, constructor in _javascript_constructed_owners(source):
            compact_name = re.sub(r"[^a-z0-9]", "", name.lower())
            compact_constructor = re.sub(r"[^a-z0-9]", "", constructor.lower())
            account_or_risk = any(
                token in f"{compact_name}{compact_constructor}"
                for token in ("account", "accounting", "risk")
            )
            categories = []
            if account_or_risk and compact_constructor.endswith("store"):
                categories.append("account/risk store")
            if account_or_risk and compact_constructor.endswith("dashboard"):
                categories.append("account/risk dashboard")
            if account_or_risk and compact_constructor.endswith("poller"):
                categories.append("account/risk poller")
            if account_or_risk and compact_constructor.endswith("fetchwrapper"):
                categories.append("account/risk fetch wrapper")
            if account_or_risk and compact_constructor.endswith("modal"):
                categories.append("account/risk modal")
            if account_or_risk and compact_constructor.endswith("riskcontrol"):
                categories.append("account/risk control")
            if "confirmationframework" in compact_constructor:
                categories.append("confirmation framework")
            if compact_constructor.endswith(
                ("eventbus", "notificationbus", "eventemitter")
            ):
                categories.append("notification/event bus")
            violations.extend(
                f"{category}: {relative}:{name}" for category in categories
            )

    allowed_external_registry_owners = {"strategyinstrumentclaims"}
    for name, definition, source_path in _schema_definitions(root):
        compact_name = _compact_identifier(name)
        compact_definition = _compact_identifier(definition)
        if compact_name not in allowed_external_registry_owners and (
            "externalorder" in compact_definition
            and any(
                marker in compact_definition
                for marker in (
                    "ownerstrategy",
                    "strategyowner",
                    "claimed",
                    "claimowner",
                )
            )
        ):
            violations.append(
                f"external-order ownership registry schema: {source_path}:{name}"
            )
        if _has_schema_accounting_command(name, definition):
            violations.append(
                f"accounting-only order command schema: {source_path}:{name}"
            )

    return violations


def audit_accounting_reuse(root: Path) -> list[str]:
    """Return violations of the designated accounting reuse ownership seams."""
    violations: list[str] = []
    required_sdk = (
        "nui.sdk.venue_binance",
        "nui.sdk.dsn",
        "nui.sdk.settings",
    )
    for module in required_sdk:
        path = root / (module.replace(".", "/") + ".py")
        if not path.is_file():
            violations.append(f"missing canonical SDK owner: {module}")

    coordinator_root = root / "ops/accounting-coordinator"
    coordinator_files = (
        sorted(coordinator_root.rglob("*.py")) if coordinator_root.exists() else []
    )
    coordinator_imports: set[str] = set()
    for path in coordinator_files:
        if path.name == "__init__.py":
            continue
        relative = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(errors="replace"), filename=str(path))
        imports = _python_imports(tree)
        coordinator_imports.update(imports)
        calls = _python_call_names(tree)
        call_site_requirements = (
            (
                "nui.sdk.venue_binance",
                "Binance",
                any("binance" in call.lower() for call in calls),
            ),
            (
                "nui.sdk.dsn",
                "DSN",
                any(
                    call.rsplit(".", 1)[-1] in {"resolve_dsn", "resolve_dsn_or_none"}
                    for call in calls
                ),
            ),
            (
                "nui.sdk.settings",
                "Settings",
                any(
                    call.startswith("settings.")
                    or call.rsplit(".", 1)[-1] in {"get_settings", "Settings"}
                    for call in calls
                ),
            ),
        )
        for module, label, is_call_site in call_site_requirements:
            if is_call_site and module not in imports:
                violations.append(f"{relative} {label} call site must import {module}")
        for name in _python_callable_names(tree):
            compact = re.sub(r"[^a-z0-9]", "", name.lower())
            if any(
                token in compact for token in ("signer", "transport", "dsn", "settings")
            ):
                violations.append(
                    f"local signer/transport/DSN/settings owner: {relative}:{name}"
                )
        forbidden_imports = {"hmac", "requests", "urllib", "urllib.request"} & imports
        if forbidden_imports:
            violations.append(
                f"local signer/transport/DSN/settings owner: {relative} imports "
                + ", ".join(sorted(forbidden_imports))
            )

    if coordinator_files:
        for module in required_sdk:
            if module not in coordinator_imports:
                violations.append(
                    f"ops/accounting-coordinator must import {module} across package"
                )

    expected_routes = {
        "/account-state": {"nui/manager/routers/diagnostics.py"},
        "/reports/capital-summary": {"nui/manager/routers/reports.py"},
        "/strategies/{sid}/profit": {"nui/manager/routers/strategies.py"},
        "/strategies/{sid}/profit_all": {"nui/manager/routers/strategies.py"},
    }
    actual_routes = _fastapi_get_route_owners(root / "nui/manager", root)
    for route, owners in expected_routes.items():
        if actual_routes.get(route, set()) != owners:
            violations.append(
                f"canonical route owner mismatch for {route}: "
                f"{sorted(actual_routes.get(route, set()))}"
            )

    expected_ui = {
        "PortfolioPage": {"nui/manager/static/v3/components/v3_app.jsx"},
        "AccountReport": {"nui/manager/static/v3/components/v3_ext.jsx"},
        "NTStore": {"nui/manager/static/v3/data/nt_data.js"},
        "NTBus": {"nui/manager/static/v3/data/nt_data.js"},
    }
    actual_ui: dict[str, set[str]] = {name: set() for name in expected_ui}
    for path in _javascript_runtime_files(root):
        relative = path.relative_to(root).as_posix()
        source = _strip_javascript_comments(path.read_text(errors="replace"))
        for name in set(_javascript_defined_names(source)) & expected_ui.keys():
            actual_ui[name].add(relative)
    for name, owners in expected_ui.items():
        if actual_ui[name] != owners:
            violations.append(
                f"canonical UI owner mismatch for {name}: {sorted(actual_ui[name])}"
            )

    event_owner = root / "nui/manager/upnl_stream.py"
    if event_owner.is_file():
        event_tree = ast.parse(
            event_owner.read_text(errors="replace"), filename=str(event_owner)
        )
        assignments = _python_literal_assignments(event_tree)
        callables = _python_callable_names(event_tree)
        if assignments.get("_UPNL_PG_CHANNEL") != "nautilus_events":
            violations.append(
                "nui/manager/upnl_stream.py must own nautilus_events transport"
            )
        if (
            "_upnl_pg_subscriber" not in callables
            or "_NOTIFY_TO_SSE_TYPE" not in assignments
        ):
            violations.append(
                "nui/manager/upnl_stream.py must own events SSE transport"
            )
    else:
        violations.append("missing events/nautilus_events transport owner")

    return violations


def _python_runtime_files(root: Path) -> list[Path]:
    return [
        path
        for path in _runtime_source_files(root, {".py", ".pyx"})
        if not path.name.startswith("test_") and path.name != "conftest.py"
    ]


def _runtime_source_files(root: Path, suffixes: set[str]) -> list[Path]:
    """Discover tracked runtime sources without hiding runtime-named directories."""
    try:
        top_level = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        if Path(top_level).resolve() != root.resolve():
            raise subprocess.CalledProcessError(1, "git rev-parse --show-toplevel")
        result = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            check=True,
            capture_output=True,
        )
        candidates = [
            root / relative.decode(errors="surrogateescape")
            for relative in result.stdout.split(b"\0")
            if relative
        ]
    except (OSError, subprocess.CalledProcessError):
        candidates = list(root.rglob("*"))

    return sorted(
        path
        for path in candidates
        if path.is_file()
        and path.suffix.lower() in suffixes
        and not _is_non_runtime_source(path.relative_to(root))
    )


def _is_non_runtime_source(relative: Path) -> bool:
    parts = tuple(part.lower() for part in relative.parts)
    non_runtime_parts = {
        ".cache",
        ".git",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".venv",
        "__pycache__",
        "build",
        "cache",
        "dist",
        "docs",
        "examples",
        "fixtures",
        "node_modules",
        "site-packages",
        "target",
        "tests",
        "tmp",
        "venv",
        "wheelhouse",
    }
    return any(part in non_runtime_parts for part in parts[:-1]) or parts[0] in {
        "data",
        "obsidian_knowledgebase",
        "retired",
    }


def _python_defined_names(tree: ast.AST) -> set[str]:
    names = _python_callable_names(tree)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                names.update(
                    child.id
                    for child in ast.walk(target)
                    if isinstance(child, ast.Name)
                )
    return names


def _python_callable_names(tree: ast.AST) -> set[str]:
    return {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }


def _cython_defined_names(source: str) -> set[str]:
    names = set(
        re.findall(
            r"^\s*(?:cdef\s+)?class\s+([A-Za-z_]\w*)",
            source,
            flags=re.MULTILINE,
        )
    )
    names.update(
        re.findall(
            r"^\s*(?:cdef|cpdef)\s+"
            r"(?:(?:public|api|inline)\s+)*"
            r"(?:[A-Za-z_][\w.\[\]]*\s+)?"
            r"([A-Za-z_]\w*)\s*\(",
            source,
            flags=re.MULTILINE,
        )
    )
    names.update(
        re.findall(
            r"^\s*cdef\s+(?:public\s+)?[A-Za-z_][\w.\[\]]*\s+"
            r"([A-Za-z_]\w*)\s*(?:=|$)",
            source,
            flags=re.MULTILINE,
        )
    )
    return names


def _cython_registry_names(source: str) -> set[str]:
    return set(
        re.findall(
            r"^\s*cdef\s+(?:public\s+)?[A-Za-z_][\w.\[\]]*\s+"
            r"([A-Za-z_]\w*)\s*=\s*(?:\{|dict\s*\()",
            source,
            flags=re.MULTILINE,
        )
    )


def _python_duplicate_capability(
    compact_name: str, accounting_context: bool
) -> str | None:
    if "binance" in compact_name and (
        "signer" in compact_name or compact_name.startswith("signbinance")
    ):
        return "Binance signer"
    if "binance" in compact_name and (
        "httptransport" in compact_name or "httpclient" in compact_name
    ):
        return "Binance HTTP transport"
    if "binance" in compact_name and "credential" in compact_name:
        return "Binance credential reader"
    if (
        "binance" in compact_name
        and "futures" in compact_name
        and "client" in compact_name
    ):
        return "Binance Futures client"
    if (
        accounting_context
        and "endpoint" in compact_name
        and any(marker in compact_name for marker in ("wrapper", "client"))
    ):
        return "coordinator-local endpoint wrapper"
    if (
        accounting_context
        and "dsn" in compact_name
        and any(marker in compact_name for marker in ("parser", "resolver", "loader"))
    ):
        return "DSN parser"
    if accounting_context and "settings" in compact_name and "loader" in compact_name:
        return "settings loader"
    if accounting_context and any(
        marker in compact_name
        for marker in (
            "databaseframework",
            "dbframework",
            "databaseclient",
            "dbclient",
        )
    ):
        return "DB framework"
    return None


def _is_allowed_python_capability_owner(category: str, relative: str) -> bool:
    allowed = {
        "Binance signer": {"nui/sdk/venue_binance.py"},
        "Binance HTTP transport": {
            "nui/sdk/venue_binance.py",
            "nautilus_core/nautilus_trader/adapters/binance/factories.py",
            "nautilus_core/nautilus_trader/adapters/binance/http/client.py",
        },
        "Binance credential reader": {
            "nui/sdk/venue_binance.py",
            "nautilus_core/nautilus_trader/adapters/binance/common/credentials.py",
        },
        "Binance Futures client": {
            "nautilus_core/nautilus_trader/adapters/binance/futures/data.py",
            "nautilus_core/nautilus_trader/adapters/binance/futures/execution.py",
        },
    }
    return relative in allowed.get(category, set())


def _python_registry_names(tree: ast.AST) -> set[str]:
    registry_names: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        value = node.value
        is_registry_value = isinstance(value, (ast.Dict, ast.Set))
        if isinstance(value, ast.Call):
            constructor = _compact_identifier(_python_qualified_name(value.func))
            is_registry_value = constructor.endswith(
                ("dict", "defaultdict", "mapping", "set")
            )
        if not is_registry_value:
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            registry_names.update(
                child.id for child in ast.walk(target) if isinstance(child, ast.Name)
            )
    return registry_names


def _python_contextual_external_order_registries(tree: ast.AST) -> set[str]:
    registry_names = _python_registry_names(tree)
    contextual_registries: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if "claim" not in _compact_identifier(node.name):
            continue
        parameters = {
            _compact_identifier(argument.arg)
            for argument in (*node.args.posonlyargs, *node.args.args)
        }
        if not {"externalorderid", "strategyid"}.issubset(parameters):
            continue
        referenced_names = {
            child.id for child in ast.walk(node) if isinstance(child, ast.Name)
        }
        for registry_name in registry_names & referenced_names:
            compact = _compact_identifier(registry_name)
            if any(marker in compact for marker in ("owner", "claim", "registry")):
                contextual_registries.add(registry_name)
    return contextual_registries


def _accounting_command_owners(tree: ast.AST) -> set[str]:
    owners: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            compact = _compact_identifier(node.name)
            if all(token in compact for token in ("accounting", "order")) and any(
                marker in compact
                for marker in ("command", "handler", "route", "endpoint")
            ):
                owners.add(node.name)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for decorator in node.decorator_list:
                    if not isinstance(decorator, ast.Call) or not decorator.args:
                        continue
                    method = _compact_identifier(_python_qualified_name(decorator.func))
                    path = decorator.args[0]
                    if (
                        method.endswith(("post", "put", "patch", "delete"))
                        and isinstance(path, ast.Constant)
                        and isinstance(path.value, str)
                        and _is_accounting_order_command_token(path.value)
                    ):
                        owners.add(f"route:{path.value}")
            elif "command" in compact:
                for statement in node.body:
                    if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
                        continue
                    if statement.value is None:
                        continue
                    targets = (
                        statement.targets
                        if isinstance(statement, ast.Assign)
                        else [statement.target]
                    )
                    target_names = {
                        child.id
                        for target in targets
                        for child in ast.walk(target)
                        if isinstance(child, ast.Name)
                    }
                    values = [
                        child.value
                        for child in ast.walk(statement.value)
                        if isinstance(child, ast.Constant)
                        and isinstance(child.value, str)
                    ]
                    for target_name in target_names:
                        if _is_accounting_command_semantic(
                            " ".join([target_name, *values])
                        ):
                            owners.add(f"{node.name}.{target_name}")
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            value = node.value
            if value is None:
                continue
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            target_names = {
                child.id
                for target in targets
                for child in ast.walk(target)
                if isinstance(child, ast.Name)
            }
            command_registry = any(
                marker in _compact_identifier(name)
                for name in target_names
                for marker in ("command", "handler", "route", "registry")
            )
            if not command_registry:
                continue
            strings = [
                child.value
                for child in ast.walk(value)
                if isinstance(child, ast.Constant) and isinstance(child.value, str)
            ]
            for token in strings:
                if _is_accounting_command_semantic(token):
                    owners.add(f"registration:{token}")
        elif isinstance(node, ast.Call):
            registration = _compact_identifier(_python_qualified_name(node.func))
            is_registration = any(
                marker in registration for marker in ("command", "handler")
            ) and any(
                action in registration
                for action in ("register", "add", "queue", "update")
            )
            if not is_registration:
                continue
            for arg in node.args:
                if (
                    isinstance(arg, ast.Constant)
                    and isinstance(arg.value, str)
                    and _is_accounting_command_semantic(arg.value)
                ):
                    owners.add(f"registration:{arg.value}")
    return owners


def _is_accounting_command_semantic(value: str) -> bool:
    compact = _compact_identifier(value)
    return "accounting" in compact and any(
        marker in compact for marker in ("order", "evidence")
    )


def _is_accounting_order_command_token(value: str) -> bool:
    compact = _compact_identifier(value)
    return _is_accounting_command_semantic(value) and any(
        marker in compact for marker in ("command", "evidence")
    )


def _python_constructed_owners(tree: ast.AST) -> set[tuple[str, str]]:
    owners: set[tuple[str, str]] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        value = node.value
        if not isinstance(value, ast.Call):
            continue
        constructor = _python_qualified_name(value.func)
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            owners.update(
                (child.id, constructor)
                for child in ast.walk(target)
                if isinstance(child, ast.Name)
            )
    return owners


def _python_qualified_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _python_qualified_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def _python_call_names(tree: ast.AST) -> set[str]:
    return {
        name
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        if (name := _python_qualified_name(node.func))
    }


def _python_http_routes(tree: ast.AST) -> set[tuple[str, str]]:
    routes: set[tuple[str, str]] = set()
    router_prefixes: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        value = node.value
        if not isinstance(value, ast.Call):
            continue
        if not _python_qualified_name(value.func).endswith("APIRouter"):
            continue
        prefix = next(
            (
                keyword.value.value
                for keyword in value.keywords
                if keyword.arg == "prefix"
                and isinstance(keyword.value, ast.Constant)
                and isinstance(keyword.value.value, str)
            ),
            "",
        )
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            if isinstance(target, ast.Name):
                router_prefixes[target.id] = prefix

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call) or not decorator.args:
                continue
            method = _python_qualified_name(decorator.func).rsplit(".", 1)[-1].lower()
            route = decorator.args[0]
            if (
                method in {"get", "post", "put", "patch", "delete"}
                and isinstance(route, ast.Constant)
                and isinstance(route.value, str)
            ):
                owner = (
                    decorator.func.value.id
                    if isinstance(decorator.func, ast.Attribute)
                    and isinstance(decorator.func.value, ast.Name)
                    else ""
                )
                prefix = router_prefixes.get(owner, "")
                combined_route = "/".join(
                    part.strip("/") for part in (prefix, route.value) if part
                )
                routes.add((method, f"/{combined_route}" if combined_route else "/"))
    return routes


def _python_runtime_strings(tree: ast.AST) -> list[str]:
    docstring_values = {
        id(body[0].value)
        for node in ast.walk(tree)
        if isinstance(
            node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        )
        and (body := getattr(node, "body", []))
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    }
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstring_values
    ]


def _python_imports(tree: ast.AST) -> set[str]:
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module)
            imports.update(f"{node.module}.{alias.name}" for alias in node.names)
    return imports


def _python_literal_assignments(tree: ast.AST) -> dict[str, object]:
    assignments: dict[str, object] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assignments[target.id] = node.value.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if isinstance(node.value, ast.Constant):
                assignments[node.target.id] = node.value.value
            elif isinstance(node.value, (ast.Dict, ast.List, ast.Set, ast.Tuple)):
                assignments[node.target.id] = "collection"
    return assignments


def _fastapi_get_route_owners(base: Path, root: Path) -> dict[str, set[str]]:
    owners: dict[str, set[str]] = {}
    if not base.exists():
        return owners
    for path in base.rglob("*.py"):
        tree = ast.parse(path.read_text(errors="replace"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call) or not decorator.args:
                    continue
                func = decorator.func
                if (
                    isinstance(func, ast.Attribute)
                    and func.attr == "get"
                    and isinstance(decorator.args[0], ast.Constant)
                    and isinstance(decorator.args[0].value, str)
                ):
                    owners.setdefault(decorator.args[0].value, set()).add(
                        path.relative_to(root).as_posix()
                    )
    return owners


def _javascript_runtime_files(root: Path) -> list[Path]:
    return [
        path
        for path in _runtime_source_files(root, {".js", ".jsx"})
        if not path.name.endswith(".min.js")
    ]


def _strip_javascript_comments(source: str) -> str:
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return re.sub(r"^\s*//.*$", "", source, flags=re.MULTILINE)


def _javascript_defined_names(source: str) -> set[str]:
    names = set(
        re.findall(
            r"\b(?:function|class)\s+([A-Za-z_$][\w$]*)|"
            r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=",
            source,
        )
    )
    flattened = {name for pair in names for name in pair if name}
    flattened.update(re.findall(r"\bwindow\.([A-Za-z_$][\w$]*)\s*=", source))
    return flattened


def _javascript_constructed_owners(source: str) -> set[tuple[str, str]]:
    return {
        (name, constructor)
        for name, constructor in re.findall(
            r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*"
            r"(?:new\s+)?((?:create)?[A-Za-z_$][\w$]*)\s*\(",
            source,
        )
    }


def _is_allowed_binance_mutation_owner(relative: str) -> bool:
    return relative in {
        "nui/sdk/venue_binance.py",
        "nautilus_core/nautilus_trader/adapters/binance/execution.py",
        "nautilus_core/nautilus_trader/adapters/binance/futures/execution.py",
        "nautilus_core/nautilus_trader/adapters/binance/http/account.py",
        "nautilus_core/nautilus_trader/adapters/binance/futures/http/account.py",
    }


def _schema_definitions(root: Path) -> list[tuple[str, str, str]]:
    definitions: list[tuple[str, str, str]] = []
    for path in _runtime_source_files(root, {".sql"}):
        relative = path.relative_to(root).as_posix()
        definitions.extend(_sql_definitions(path.read_text(errors="replace"), relative))

    alembic_root = root / "alembic"
    if alembic_root.exists():
        for path in alembic_root.rglob("*.py"):
            relative = path.relative_to(root).as_posix()
            tree = ast.parse(path.read_text(errors="replace"), filename=str(path))
            for node in ast.walk(tree):
                operation = (
                    _python_qualified_name(node.func)
                    if isinstance(node, ast.Call)
                    else ""
                )
                if operation.endswith(
                    (
                        "create_table",
                        "create_view",
                        "create_function",
                        "add_column",
                        "alter_column",
                        "create_check_constraint",
                        "create_unique_constraint",
                    )
                ):
                    constants = [
                        child.value
                        for child in ast.walk(node)
                        if isinstance(child, ast.Constant)
                        and isinstance(child.value, str)
                    ]
                    if constants:
                        name_index = (
                            1
                            if operation.endswith(
                                ("create_check_constraint", "create_unique_constraint")
                            )
                            and len(constants) > 1
                            else 0
                        )
                        definitions.append(
                            (
                                constants[name_index],
                                " ".join([operation, *constants]),
                                relative,
                            )
                        )
                elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                    definitions.extend(_sql_definitions(node.value, relative))
    return definitions


def _sql_definitions(source: str, relative: str) -> list[tuple[str, str, str]]:
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    source = re.sub(r"--.*$", "", source, flags=re.MULTILINE)
    pattern = re.compile(
        r"\b(?:"
        r"CREATE\s+(?:OR\s+REPLACE\s+)?"
        r"(?:MATERIALIZED\s+VIEW|TABLE|VIEW|FUNCTION)\s+"
        r"(?:IF\s+NOT\s+EXISTS\s+)?"
        r"(?:[\"`]?[A-Za-z_][A-Za-z0-9_]*[\"`]?\.)?"
        r"[\"`]?(?P<create>[A-Za-z_][A-Za-z0-9_]*)[\"`]?"
        r"|ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?"
        r"(?:[\"`]?[A-Za-z_][A-Za-z0-9_]*[\"`]?\.)?"
        r"[\"`]?(?P<alter_table>[A-Za-z_][A-Za-z0-9_]*)[\"`]?"
        r"|(?:CREATE|ALTER)\s+TYPE\s+"
        r"(?:[\"`]?[A-Za-z_][A-Za-z0-9_]*[\"`]?\.)?"
        r"[\"`]?(?P<type_name>[A-Za-z_][A-Za-z0-9_]*)[\"`]?"
        r")",
        flags=re.IGNORECASE,
    )
    matches = list(pattern.finditer(source))
    definitions = []
    for index, match in enumerate(matches):
        name = next(group for group in match.groups() if group is not None)
        end = matches[index + 1].start() if index + 1 < len(matches) else len(source)
        definitions.append((name, source[match.start() : end], relative))
    return definitions


def _compact_identifier(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def _has_schema_accounting_command(name: str, definition: str) -> bool:
    compact_name = _compact_identifier(name)
    is_observational_owner = any(
        marker in compact_name
        for marker in ("event", "observation", "readmodel", "projection")
    )
    if is_observational_owner:
        return False

    tokens = {
        _compact_identifier(token)
        for token in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", definition)
    }
    if any(
        "accounting" in token
        and "command" in token
        and ("order" in token or "evidence" in token)
        for token in tokens
    ):
        return True

    has_command_discriminator = any(
        token in {"command", "commandtype", "commandname", "action", "type"}
        or token.endswith("commandtype")
        for token in tokens
    )
    has_accounting_only_value = any(
        "accounting" in token and ("order" in token or "evidence" in token)
        for token in tokens
    )
    return has_command_discriminator and has_accounting_only_value


def pytest_terminal_summary(terminalreporter, exitstatus):
    """Emit only redacted pytest diagnostics; never change the selection or verdict."""
    if exitstatus:
        return
    try:
        _report_lane(terminalreporter)
    except Exception:
        # Unrecognized plugin data must withhold evidence, not change
        # the pytest exit code. The external comparator requires all five.
        return


def _report_lane(terminalreporter):
    import hashlib
    import os

    env = os.environ
    action = env.get("NT_V4_LANE_STEP")
    if (env.get("GITHUB_JOB") != "accounting-contract"
            or action not in ("reuse", "phase1", "isolated", "phase2")):
        return

    prefix = "tests/accounting/test_release_lane.py::"
    phases = {key: [] for key in ("setup", "call", "teardown", "deselected")}
    for category, entries in terminalreporter.stats.items():
        for entry in entries:
            node = getattr(entry, "nodeid", None)
            if not node or not node.startswith(prefix):
                continue
            if category == "deselected":
                phases[category].append(node)
            elif hasattr(entry, "when"):
                if entry.when not in phases or not entry.passed or hasattr(entry, "wasxfail"):
                    return
                phases[entry.when].append(node)
    passed = sorted(phases["call"])
    if not passed or sorted(phases["setup"]) != passed or sorted(phases["teardown"]) != passed:
        return

    def digest(data):
        return hashlib.sha256(data.encode()).hexdigest()

    fields = ("GITHUB_EVENT_NAME", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "GITHUB_SHA")
    if not all(env.get(k) for k in fields):
        return
    context = digest("\0".join(env[k] for k in fields))
    ids = [digest("".join(item + "\n" for item in sorted(group)))
           for group in (passed, phases["deselected"])]
    terminalreporter.write_line(" ".join(["NTV4_LANE", context, digest(action), *ids]))
