"""Effect-free static checks for the PF1.1 schema-adoption design contract."""

from __future__ import annotations

import ast
import hashlib
import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml


REPO = Path(__file__).resolve().parents[2]
SPEC = (
    REPO
    / "docs"
    / "superpowers"
    / "specs"
    / "2026-12-08-v4-pf1-schema-identity-contract.md"
)
FLEET = REPO / "config/v4/fleet.lock.yaml"
CI = REPO / ".github/workflows/ci.yml"
CONTRACT_MARKER = "PF1_SCHEMA_IDENTITY_CONTRACT_V1"

EXPECTED_REVISIONS = [
    "001_baseline",
    "002_drop_dead_tables",
    "003_live_trades_numeric",
    "004_operational_money_numeric",
    "005_timestamp_convention",
    "006_drop_queue_fill_alerts",
    "007_drop_order_book_snapshots",
    "008_drop_command_log",
    "009_drop_commands",
    "010_drop_order_attempts_cluster",
    "011_accounting_observation",
    "012_accounting_journal",
    "013_accounting_transfer_type",
    "014_extend_strategy_accounting",
    "015_fix_nui_pnl_misattribution",
    "016_fixed_capital_reservations",
    "017_epoch_scoped_ingestion",
    "018_epoch_owned_progress",
]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        assert key not in result, f"duplicate JSON key in PF1.1 contract: {key}"
        result[key] = value
    return result


def _contract() -> dict[str, Any]:
    assert SPEC.is_file(), f"missing approved PF1.1 contract: {SPEC.relative_to(REPO)}"
    text = SPEC.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"<!-- {CONTRACT_MARKER}_BEGIN -->\s*```json\s*(.*?)\s*```\s*"
        rf"<!-- {CONTRACT_MARKER}_END -->",
        re.DOTALL,
    )
    match = pattern.search(text)
    assert match, f"missing unique {CONTRACT_MARKER} JSON block"
    assert len(pattern.findall(text)) == 1
    return json.loads(match.group(1), object_pairs_hook=_no_duplicate_keys)


def _literal_assignment(tree: ast.Module, name: str) -> Any:
    for node in tree.body:
        if isinstance(node, ast.Assign):
            if any(
                isinstance(target, ast.Name) and target.id == name
                for target in node.targets
            ):
                return ast.literal_eval(node.value)
    raise AssertionError(f"missing literal {name} assignment")


def _canonical_name(name: str, *, relation: bool) -> str:
    normalized = re.sub(r"\s*\.\s*", ".", name.replace('"', "")).lower()
    if relation and "." not in normalized:
        return f"public.{normalized}"
    return normalized


def _identity(kind: str, name: str, *, relation: bool = True) -> str:
    normalized_kind = kind.lower().replace("materialized ", "materialized_")
    return f"{normalized_kind}:{_canonical_name(name, relation=relation)}"


def _balanced(text: str, opening: int) -> tuple[str, int]:
    assert text[opening] == "("
    depth = 1
    cursor = opening + 1
    quote: str | None = None
    while cursor < len(text) and depth:
        character = text[cursor]
        if quote:
            if character == quote and text[cursor - 1] != "\\":
                quote = None
        elif character in {'"', "'"}:
            quote = character
        elif character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
        cursor += 1
    assert depth == 0, "unbalanced SQL declaration"
    return text[opening + 1 : cursor - 1], cursor


def _split_top_level(value: str) -> list[str]:
    parts: list[str] = []
    start = 0
    depth = 0
    quote: str | None = None
    for index, character in enumerate(value):
        if quote:
            if character == quote and value[index - 1] != "\\":
                quote = None
        elif character in {'"', "'"}:
            quote = character
        elif character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
        elif character == "," and depth == 0:
            parts.append(value[start:index].strip())
            start = index + 1
    tail = value[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _normalize_argument_type(argument: str) -> str | None:
    value = re.split(r"\s+(?:DEFAULT|=)\s*", argument.strip(), maxsplit=1, flags=re.I)[
        0
    ]
    tokens = value.split()
    if not tokens:
        return None
    mode = tokens[0].lower()
    if mode in {"in", "out", "inout", "variadic"}:
        tokens = tokens[1:]
        if mode == "out":
            return None
    type_starters = {
        "bigint",
        "boolean",
        "bytea",
        "character",
        "date",
        "decimal",
        "double",
        "int",
        "integer",
        "interval",
        "json",
        "jsonb",
        "numeric",
        "real",
        "smallint",
        "text",
        "time",
        "timestamp",
        "timestamptz",
        "uuid",
    }
    if len(tokens) > 1 and tokens[0].lower().split(".")[-1] not in type_starters:
        tokens = tokens[1:]
    normalized = " ".join(tokens).lower()
    normalized = re.sub(r"\s+", " ", normalized)
    normalized = re.sub(r"\s*,\s*", ",", normalized)
    normalized = re.sub(r"\(\s*", "(", normalized)
    normalized = re.sub(r"\s*\)", ")", normalized)
    aliases = {"int": "integer", "int4": "integer", "int8": "bigint"}
    return aliases.get(normalized, normalized)


def _callable_signature(arguments: str) -> str:
    types = [
        normalized
        for argument in _split_top_level(arguments)
        if (normalized := _normalize_argument_type(argument)) is not None
    ]
    return ",".join(types)


def _sql_payload(path: Path) -> str:
    source = path.read_text(encoding="utf-8")
    if path.suffix == ".sql":
        return source
    tree = ast.parse(source, filename=str(path))
    docstrings = {
        id(container.body[0].value)
        for container in ast.walk(tree)
        if isinstance(
            container, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        )
        and container.body
        and isinstance(container.body[0], ast.Expr)
        and isinstance(container.body[0].value, ast.Constant)
        and isinstance(container.body[0].value.value, str)
    }
    fstring_fragments = {
        id(value)
        for joined in ast.walk(tree)
        if isinstance(joined, ast.JoinedStr)
        for value in joined.values
        if isinstance(value, ast.Constant)
    }
    strings = [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
        and id(node) not in fstring_fragments
    ]
    strings.extend(
        "".join(
            value.value if isinstance(value, ast.Constant) else "__dynamic__"
            for value in joined.values
        )
        for joined in ast.walk(tree)
        if isinstance(joined, ast.JoinedStr)
    )
    return "\n".join(strings)


def _without_sql_comments(source: str) -> str:
    source = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
    return re.sub(r"--[^\n]*", "", source)


def _source_paths() -> list[Path]:
    return [
        *sorted((REPO / "postgres/init").glob("*.sql")),
        *sorted((REPO / "alembic/versions").glob("*.py")),
    ]


def _declared_objects() -> dict[str, list[str]]:
    """Return source-declared identities; generated catalog objects are excluded."""
    identifier = r'(?:"[^"]+"|[A-Za-z_][\w$]*)(?:\s*\.\s*(?:"[^"]+"|[A-Za-z_][\w$]*))?'
    discovered: dict[str, set[str]] = {}
    deferred_index_drops: list[tuple[str, str]] = []

    def add(identity: str, relative: str) -> None:
        discovered.setdefault(identity, set()).add(relative)

    for path in _source_paths():
        relative = path.relative_to(REPO).as_posix()
        source = _without_sql_comments(_sql_payload(path))
        relation_pattern = re.compile(
            rf"\b(?:CREATE(?:\s+OR\s+REPLACE)?|ALTER|DROP)\s+"
            rf"(TABLE|VIEW|MATERIALIZED\s+VIEW|SEQUENCE|TYPE)\s+"
            rf"(?:IF\s+(?:NOT\s+)?EXISTS\s+)?(?:ONLY\s+)?({identifier})",
            re.IGNORECASE,
        )
        global_pattern = re.compile(
            rf"\b(?:CREATE|ALTER|DROP)\s+(EXTENSION|ROLE|SCHEMA)\s+"
            rf"(?:IF\s+(?:NOT\s+)?EXISTS\s+)?({identifier})",
            re.IGNORECASE,
        )
        for match in relation_pattern.finditer(source):
            if "__dynamic__" not in match.group(2):
                add(_identity(match.group(1), match.group(2)), relative)
        for match in global_pattern.finditer(source):
            if "__dynamic__" not in match.group(2):
                add(_identity(match.group(1), match.group(2), relation=False), relative)

        callable_pattern = re.compile(
            rf"\b(?:CREATE(?:\s+OR\s+REPLACE)?|ALTER|DROP)\s+"
            rf"(FUNCTION|PROCEDURE)\s+(?:IF\s+EXISTS\s+)?({identifier})\s*\(",
            re.IGNORECASE,
        )
        for match in callable_pattern.finditer(source):
            arguments, _ = _balanced(source, match.end() - 1)
            name = _canonical_name(match.group(2), relation=True)
            signature = _callable_signature(arguments)
            add(f"{match.group(1).lower()}:{name}({signature})", relative)

        table_constraint_pattern = re.compile(
            rf"\bALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?"
            rf"({identifier}).*?\b(?:ADD|DROP)\s+CONSTRAINT\s+({identifier})",
            re.IGNORECASE | re.DOTALL,
        )
        for match in table_constraint_pattern.finditer(source):
            relation = _canonical_name(match.group(1), relation=True)
            name = _canonical_name(match.group(2), relation=False)
            add(f"constraint:{relation}#{name}", relative)

        create_table_pattern = re.compile(
            rf"\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?({identifier})\s*\(",
            re.IGNORECASE,
        )
        for match in create_table_pattern.finditer(source):
            body, _ = _balanced(source, match.end() - 1)
            relation = _canonical_name(match.group(1), relation=True)
            for constraint in re.finditer(
                rf"\bCONSTRAINT\s+({identifier})", body, re.IGNORECASE
            ):
                name = _canonical_name(constraint.group(1), relation=False)
                add(f"constraint:{relation}#{name}", relative)

        trigger_pattern = re.compile(
            rf"\b(?:CREATE\s+(?:CONSTRAINT\s+)?|DROP\s+)TRIGGER\s+"
            rf"(?:IF\s+EXISTS\s+)?({identifier}).*?\bON\s+({identifier})",
            re.IGNORECASE | re.DOTALL,
        )
        for match in trigger_pattern.finditer(source):
            name = _canonical_name(match.group(1), relation=False)
            relation = _canonical_name(match.group(2), relation=True)
            add(f"trigger:{relation}#{name}", relative)

        create_index_pattern = re.compile(
            rf"\bCREATE\s+(?:UNIQUE\s+)?INDEX\s+(?:CONCURRENTLY\s+)?"
            rf"(?:IF\s+NOT\s+EXISTS\s+)?({identifier})\s+ON\s+"
            rf"(?:ONLY\s+)?({identifier})",
            re.IGNORECASE,
        )
        for match in create_index_pattern.finditer(source):
            name = _canonical_name(match.group(1), relation=False).split(".")[-1]
            relation = _canonical_name(match.group(2), relation=True)
            add(f"index:{relation}#{name}", relative)
        drop_index_pattern = re.compile(
            rf"\bDROP\s+INDEX\s+(?:CONCURRENTLY\s+)?(?:IF\s+EXISTS\s+)?"
            rf"({identifier})",
            re.IGNORECASE,
        )
        deferred_index_drops.extend(
            (
                _canonical_name(match.group(1), relation=False).split(".")[-1],
                relative,
            )
            for match in drop_index_pattern.finditer(source)
        )

        if path.suffix != ".py":
            continue
        python_source = path.read_text(encoding="utf-8")
        tree = ast.parse(python_source, filename=relative)
        constraint_ops = {
            "create_check_constraint",
            "create_exclude_constraint",
            "create_foreign_key",
            "create_primary_key",
            "create_unique_constraint",
        }
        table_ops = {
            "add_column",
            "alter_column",
            "create_table_comment",
            "drop_column",
            "drop_table_comment",
        }

        def literal_argument(node: ast.Call, index: int) -> str | None:
            if len(node.args) <= index:
                return None
            try:
                value = ast.literal_eval(node.args[index])
            except (ValueError, TypeError):
                return None
            return value if isinstance(value, str) else None

        def literal_keyword(node: ast.Call, name: str) -> str | None:
            keyword = next(
                (item for item in node.keywords if item.arg == name),
                None,
            )
            if keyword is None:
                return None
            try:
                value = ast.literal_eval(keyword.value)
            except (ValueError, TypeError):
                return None
            return value if isinstance(value, str) else None

        for node in ast.walk(tree):
            is_op_call = (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "op"
                and node.args
            )
            if not is_op_call:
                continue
            operation = node.func.attr
            if operation in {"create_table", "drop_table", *table_ops}:
                table_name = literal_argument(node, 0)
                if table_name:
                    schema = literal_keyword(node, "schema")
                    relation = _canonical_name(
                        f"{schema}.{table_name}" if schema else table_name,
                        relation=True,
                    )
                    add(f"table:{relation}", relative)
                    if operation == "create_table":
                        nested_constraint_types = {
                            "CheckConstraint",
                            "ForeignKeyConstraint",
                            "PrimaryKeyConstraint",
                            "UniqueConstraint",
                        }
                        for argument in node.args[1:]:
                            if not (
                                isinstance(argument, ast.Call)
                                and isinstance(argument.func, ast.Attribute)
                                and isinstance(argument.func.value, ast.Name)
                                and argument.func.value.id == "sa"
                                and argument.func.attr in nested_constraint_types
                            ):
                                continue
                            name = literal_keyword(argument, "name")
                            if name:
                                add(
                                    f"constraint:{relation}#{name.lower()}",
                                    relative,
                                )
            elif operation in {"create_index", "drop_index"}:
                name = literal_argument(node, 0)
                table_name = literal_argument(node, 1)
                if name and table_name:
                    relation = _canonical_name(table_name, relation=True)
                    add(f"index:{relation}#{name.lower()}", relative)
            elif operation in constraint_ops:
                name = literal_argument(node, 0)
                table_name = literal_argument(node, 1)
                if name and table_name:
                    relation = _canonical_name(table_name, relation=True)
                    add(f"constraint:{relation}#{name.lower()}", relative)
                    add(f"table:{relation}", relative)

    index_identities = {
        identity.split("#", maxsplit=1)[1]: identity
        for identity in discovered
        if identity.startswith("index:")
    }
    for name, relative in deferred_index_drops:
        if identity := index_identities.get(name):
            add(identity, relative)
    return {identity: sorted(paths) for identity, paths in sorted(discovered.items())}


def _source_hashes() -> dict[str, str]:
    return {
        path.relative_to(REPO).as_posix(): _sha256(path) for path in _source_paths()
    }


def _static_string(
    node: ast.AST,
    module_values: dict[str, str],
    local_values: dict[str, str],
) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return local_values.get(node.id, module_values.get(node.id))
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _static_string(node.left, module_values, local_values)
        right = _static_string(node.right, module_values, local_values)
        return left + right if left is not None and right is not None else None
    if isinstance(node, ast.JoinedStr):
        return "".join(
            value.value if isinstance(value, ast.Constant) else "__dynamic__"
            for value in node.values
        )
    return None


def _alembic_upgrade_sql(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    functions = {
        node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)
    }
    module_values: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name):
                if value := _static_string(node.value, module_values, {}):
                    module_values[target.id] = value

    fragments: list[str] = []

    def evaluate_expression(
        node: ast.AST,
        local_values: dict[str, str | bool],
        stack: tuple[str, ...],
    ) -> str | bool | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, bool)):
            return node.value
        if isinstance(node, ast.Name):
            return local_values.get(node.id, module_values.get(node.id))
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left = evaluate_expression(node.left, local_values, stack)
            right = evaluate_expression(node.right, local_values, stack)
            if isinstance(left, str) and isinstance(right, str):
                return left + right
            return None
        if isinstance(node, ast.IfExp):
            condition = evaluate_expression(node.test, local_values, stack)
            if not isinstance(condition, bool):
                return None
            branch = node.body if condition else node.orelse
            return evaluate_expression(branch, local_values, stack)
        if isinstance(node, ast.JoinedStr):
            values: list[str] = []
            for part in node.values:
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    values.append(part.value)
                    continue
                if isinstance(part, ast.FormattedValue):
                    value = evaluate_expression(part.value, local_values, stack)
                    if not isinstance(value, (str, bool)):
                        return None
                    values.append(str(value))
                    continue
                return None
            return "".join(values)
        if isinstance(node, ast.Call):
            return evaluate_pure_function(node, local_values, stack)
        return None

    def evaluate_pure_function(
        call: ast.Call,
        caller_values: dict[str, str | bool],
        stack: tuple[str, ...],
    ) -> str | None:
        if not isinstance(call.func, ast.Name):
            return None
        name = call.func.id
        if name in stack or name not in functions or name in {"upgrade", "downgrade"}:
            return None
        function = functions[name]
        parameters = [*function.args.posonlyargs, *function.args.args]
        known_parameters = {parameter.arg for parameter in parameters}
        known_parameters.update(parameter.arg for parameter in function.args.kwonlyargs)
        bound: dict[str, str | bool] = {}
        for parameter, argument in zip(parameters, call.args, strict=False):
            value = evaluate_expression(argument, caller_values, stack)
            if not isinstance(value, (str, bool)):
                return None
            bound[parameter.arg] = value
        for keyword in call.keywords:
            if keyword.arg is None or keyword.arg not in known_parameters:
                return None
            value = evaluate_expression(keyword.value, caller_values, stack)
            if not isinstance(value, (str, bool)):
                return None
            bound[keyword.arg] = value

        function_stack = (*stack, name)
        for statement in function.body:
            if isinstance(statement, (ast.Assign, ast.AnnAssign)):
                target = (
                    statement.targets[0]
                    if isinstance(statement, ast.Assign) and len(statement.targets) == 1
                    else statement.target
                    if isinstance(statement, ast.AnnAssign)
                    else None
                )
                if not isinstance(target, ast.Name) or statement.value is None:
                    return None
                value = evaluate_expression(statement.value, bound, function_stack)
                if not isinstance(value, (str, bool)):
                    return None
                bound[target.id] = value
                continue
            if isinstance(statement, ast.Return) and statement.value is not None:
                value = evaluate_expression(statement.value, bound, function_stack)
                return value if isinstance(value, str) else None
            return None
        return None

    def visit_block(
        statements: list[ast.stmt],
        local_values: dict[str, str | bool],
        stack: tuple[str, ...],
    ) -> None:
        for statement in statements:
            if isinstance(statement, (ast.Assign, ast.AnnAssign)):
                target = (
                    statement.targets[0]
                    if isinstance(statement, ast.Assign) and len(statement.targets) == 1
                    else statement.target
                    if isinstance(statement, ast.AnnAssign)
                    else None
                )
                value_node = statement.value
                if isinstance(target, ast.Name) and value_node is not None:
                    value = evaluate_expression(value_node, local_values, stack)
                    if isinstance(value, (str, bool)):
                        local_values[target.id] = value
                continue
            if isinstance(statement, ast.Expr) and isinstance(
                statement.value, ast.Call
            ):
                call = statement.value
                if (
                    isinstance(call.func, ast.Attribute)
                    and isinstance(call.func.value, ast.Name)
                    and call.func.value.id == "op"
                    and call.func.attr == "execute"
                    and call.args
                ):
                    value = evaluate_expression(call.args[0], local_values, stack)
                    if isinstance(value, str) and value:
                        fragments.append(value)
                    continue
                if isinstance(call.func, ast.Name) and call.func.id in functions:
                    name = call.func.id
                    if name in stack or name == "downgrade":
                        continue
                    function = functions[name]
                    bound: dict[str, str] = {}
                    for parameter, argument in zip(
                        function.args.args, call.args, strict=False
                    ):
                        value = evaluate_expression(argument, local_values, stack)
                        if isinstance(value, str):
                            bound[parameter.arg] = value
                    visit_block(function.body, bound, (*stack, name))
                    continue
            if isinstance(statement, ast.If):
                visit_block(statement.body, local_values.copy(), stack)
                visit_block(statement.orelse, local_values.copy(), stack)
            elif isinstance(statement, (ast.For, ast.While)):
                visit_block(statement.body, local_values.copy(), stack)
                visit_block(statement.orelse, local_values.copy(), stack)
            elif isinstance(statement, ast.Try):
                visit_block(statement.body, local_values.copy(), stack)
                for handler in statement.handlers:
                    visit_block(handler.body, local_values.copy(), stack)
                visit_block(statement.orelse, local_values.copy(), stack)
                visit_block(statement.finalbody, local_values.copy(), stack)
            elif isinstance(statement, (ast.With, ast.AsyncWith)):
                visit_block(statement.body, local_values.copy(), stack)

    upgrade = functions.get("upgrade")
    assert upgrade is not None, path.relative_to(REPO).as_posix()
    visit_block(upgrade.body, {}, ("upgrade",))
    return fragments


def _callable_operation_events(source: str, relative: str) -> list[dict[str, str]]:
    identifier = r'(?:(?:"[^"]+")|(?:[A-Za-z_][\w$]*))(?:\s*\.\s*(?:(?:"[^"]+")|(?:[A-Za-z_][\w$]*)))?'
    pattern = re.compile(
        rf"\b(?P<verb>CREATE(?:\s+OR\s+REPLACE)?|ALTER|DROP)\s+"
        rf"(?P<kind>FUNCTION|PROCEDURE)\s+(?:IF\s+EXISTS\s+)?"
        rf"(?P<name>{identifier})\s*\(",
        re.IGNORECASE,
    )
    events: list[dict[str, str]] = []
    cleaned = _without_sql_comments(source)
    for match in pattern.finditer(cleaned):
        arguments, _ = _balanced(cleaned, match.end() - 1)
        verb = re.sub(r"\s+", " ", match.group("verb").strip().lower())
        operation = "replace" if verb == "create or replace" else verb
        name = _canonical_name(match.group("name"), relation=True)
        signature = _callable_signature(arguments)
        events.append(
            {
                "identity": f"{match.group('kind').lower()}:{name}({signature})",
                "operation": operation,
                "source": relative,
            }
        )
    return events


def _object_lifecycle_projection() -> dict[str, dict[str, str]]:
    events: list[dict[str, str]] = []
    for path in sorted((REPO / "postgres/init").glob("*.sql")):
        relative = path.relative_to(REPO).as_posix()
        events.extend(_callable_operation_events(path.read_text(), relative))
    for path in sorted((REPO / "alembic/versions").glob("*.py")):
        relative = path.relative_to(REPO).as_posix()
        for fragment in _alembic_upgrade_sql(path):
            events.extend(_callable_operation_events(fragment, relative))

    projection: dict[str, dict[str, str]] = {}
    for event in events:
        operation = event["operation"]
        if operation not in {"create", "replace", "drop"}:
            continue
        projection[event["identity"]] = {
            "last_operation": operation,
            "last_source": event["source"],
            "head_presence": "absent" if operation == "drop" else "present",
        }
    return dict(sorted(projection.items()))


def _parent_relation(identity: str) -> str | None:
    kind, subject = identity.split(":", maxsplit=1)
    if kind in {"constraint", "index", "trigger"}:
        return subject.split("#", maxsplit=1)[0]
    if kind in {"table", "view", "materialized_view", "sequence"}:
        return subject
    return None


def _expected_object_records() -> list[dict[str, Any]]:
    declared = _declared_objects()
    hashes = _source_hashes()
    lifecycle = _object_lifecycle_projection()
    retired_relations = {
        "public.backtest_results",
        "public.queue_fill_alerts",
        "public.order_book_snapshots",
        "public.command_log",
        "public.commands",
        "public.order_attempts",
    }
    records: list[dict[str, Any]] = []
    for identity, paths in declared.items():
        kind, subject = identity.split(":", maxsplit=1)
        relation = _parent_relation(identity)
        source_only_58 = paths == [
            "postgres/init/58_reconciliation_identity_repair.sql"
        ]
        accounting_only = all(
            path.startswith("alembic/versions/") for path in paths
        ) and any(
            Path(path).name[:3].isdigit() and 11 <= int(Path(path).name[:3]) <= 18
            for path in paths
        )
        if kind == "role":
            owner = "cluster_role_identity"
            acl = "role_membership_source_exact"
        elif kind == "extension":
            owner = "cluster_bootstrap_owner"
            acl = "extension_cluster_policy"
        elif source_only_58:
            owner = "identity_repair_owner"
            acl = "identity_repair_least_privilege"
        elif accounting_only:
            owner = "accounting_owner"
            acl = "accounting_least_privilege"
        elif relation and relation.startswith("marketdata."):
            owner = "nt_trading_ops_bootstrap_owner"
            acl = "marketdata_read_write_profiles"
        else:
            owner = "nt_trading_ops_bootstrap_owner"
            acl = "bootstrap_grants_with_source_revokes"

        if lifecycle.get(identity, {}).get("head_presence") == "absent":
            disposition = "retired_at_018"
        elif identity == "table:public.ab_test_results":
            disposition = "blocked_conflict"
        elif any(
            path
            in {
                "postgres/init/57_restart_drawdown_baselines.sql",
                "postgres/init/58_reconciliation_identity_repair.sql",
            }
            for path in paths
        ):
            disposition = "fresh_only_pending_forward_revision"
        elif relation in retired_relations:
            disposition = "retired_at_018"
        elif any(
            path.startswith("alembic/versions/")
            and Path(path).name[:3].isdigit()
            and 11 <= int(Path(path).name[:3]) <= 18
            for path in paths
        ):
            disposition = "adopt_exact_018"
        else:
            disposition = "retain_and_measure"

        sources = [{"path": path, "sha256": hashes[path]} for path in paths]
        dependencies = [f"source:{source['path']}" for source in sources]
        if kind in {"constraint", "index", "trigger"}:
            dependencies.append(f"relation:{relation}")
        records.append(
            {
                "identity": identity,
                "sources": sources,
                "owner": owner,
                "acl": acl,
                "dependencies": dependencies,
                "disposition": disposition,
            }
        )
    return records


def _normalize_scalar_type(type_name: str) -> str:
    normalized = re.sub(r"\s+", " ", type_name.strip().lower())
    normalized = re.sub(r"\(\s*", "(", normalized)
    normalized = re.sub(r"\s*,\s*", ",", normalized)
    normalized = re.sub(r"\s*\)", ")", normalized)
    if normalized in {"timestamp with time zone", "datetime(timezone=true)"}:
        return "timestamptz"
    if normalized in {"timestamp without time zone", "datetime(timezone=false)"}:
        return "timestamp"
    if normalized.startswith("decimal"):
        return normalized.replace("decimal", "numeric", 1)
    return normalized


EXPLICIT_ABSOLUTE_INSTANT_UNITS = {
    ("entry_ts", "bigint"): "nanoseconds_utc",
    ("exit_ts", "bigint"): "nanoseconds_utc",
    ("ts_event", "bigint"): "nanoseconds_utc",
    ("ts_init", "bigint"): "nanoseconds_utc",
    ("ts_opened", "bigint"): "nanoseconds_utc",
    ("ts_closed", "bigint"): "nanoseconds_utc",
    ("ts_calculated", "bigint"): "nanoseconds_utc",
    ("ts_event_ns", "bigint"): "nanoseconds_utc",
    ("intent_time_ns", "bigint"): "nanoseconds_utc",
    ("p_funding_timestamp_ns", "bigint"): "nanoseconds_utc",
    ("p_observed_at_ns", "bigint"): "nanoseconds_utc",
    ("quantity_at_ns", "bigint"): "nanoseconds_utc",
    ("entry_ts_ns", "bigint"): "nanoseconds_utc",
    ("exit_ts_ns", "bigint"): "nanoseconds_utc",
    ("ts_ns", "bigint"): "nanoseconds_utc",
    ("now_ns", "numeric"): "nanoseconds_utc",
    ("received_ns", "numeric"): "nanoseconds_utc",
    ("same_side_ts", "numeric"): "nanoseconds_utc",
}

EXPLICIT_DURATION_UNITS = {
    ("duration_ns", "bigint"): "nanoseconds_duration",
    ("hold_duration_ns", "bigint"): "nanoseconds_duration",
    ("hold_hours", "double precision"): "duration_hours",
    ("p_lease_seconds", "double precision"): "duration_seconds",
}

LEGACY_EPOCH_SECOND_FIELDS = {
    "_ts",
    "acked_at",
    "claim_epoch",
    "completed_at",
    "created_at",
    "created_ts",
    "finalize_epoch",
    "identity_repair_verification_lease_expires_ts",
    "identity_repair_verification_next_attempt_ts",
    "issued_at",
    "issued_epoch",
    "last_data_ts",
    "last_heartbeat",
    "lease_expires_ts",
    "next_attempt_epoch",
    "peak_seeded_at",
    "recovery_epoch",
    "registered_at",
    "repair_now_epoch",
    "sent_at",
    "sent_ts",
    "ts",
    "updated_at",
}

EXPLICIT_NON_TEMPORAL_UNITS = {
    ("epoch_baseline", "numeric(38,18)"): "decimal_precision_38_scale_18",
}

TEMPORAL_UNIT_TOKEN = re.compile(
    r"(?:ns|us|ms|nano(?:second)?s?|micro(?:second)?s?|"
    r"milli(?:second)?s?|sec(?:ond)?s?|min(?:ute)?s?|hours?|days?)"
)
TEMPORAL_SEMANTIC_TOKEN = re.compile(
    r"(?:ts|now|elapsed|expir(?:y|e|es|ed|ation)|since|until|deadlines?|"
    r"timeouts?|latenc(?:y|ies)|ttl|ages?|durations?|timestamps?|times?|"
    r"dates?|epochs?|temporal)"
)
TEMPORAL_FIELD_SHAPE = re.compile(
    r"(?:^ts_|_ts$|_opened$|_closed$|_calculated$|_received$|_at$)"
)


def _has_ambiguous_temporal_semantics(field: str) -> bool:
    tokens = [token for token in field.split("_") if token]
    return bool(
        TEMPORAL_FIELD_SHAPE.search(field)
        or any(TEMPORAL_UNIT_TOKEN.fullmatch(token) for token in tokens)
        or any(TEMPORAL_SEMANTIC_TOKEN.fullmatch(token) for token in tokens)
    )


def _scalar_unit(field: str, type_name: str) -> str:
    if type_name == "timestamptz":
        return "utc_instant"
    if type_name == "timestamp":
        return "timezone_unspecified"
    if type_name == "date":
        return "calendar_date"
    if unit := EXPLICIT_ABSOLUTE_INSTANT_UNITS.get((field, type_name)):
        return unit
    if unit := EXPLICIT_DURATION_UNITS.get((field, type_name)):
        return unit
    if unit := EXPLICIT_NON_TEMPORAL_UNITS.get((field, type_name)):
        return unit
    if type_name == "double precision":
        if field in LEGACY_EPOCH_SECOND_FIELDS:
            return "legacy_epoch_seconds_compatibility_non_authoritative"
        assert not _has_ambiguous_temporal_semantics(field), (
            f"ambiguous double precision temporal unit for {field}"
        )
        return "legacy_double_precision_non_authoritative"
    if type_name == "bigint":
        assert not _has_ambiguous_temporal_semantics(field), (
            f"ambiguous bigint temporal unit for {field}"
        )
        return "integer_count_or_identifier"
    numeric_match = re.fullmatch(r"numeric\((\d+)(?:,(\d+))?\)", type_name)
    if type_name == "numeric" or numeric_match:
        assert not _has_ambiguous_temporal_semantics(field), (
            f"ambiguous numeric temporal unit for {field}"
        )
        if numeric_match:
            if numeric_match.group(2) is None:
                return f"decimal_precision_{numeric_match.group(1)}"
            return (
                f"decimal_precision_{numeric_match.group(1)}_scale_"
                f"{numeric_match.group(2)}"
            )
    return "arbitrary_precision_decimal"


SCALAR_TYPE_PATTERN = (
    r"NUMERIC\s*(?:\(\s*\d+\s*(?:,\s*\d+\s*)?\))?|"
    r"DECIMAL\s*(?:\(\s*\d+\s*(?:,\s*\d+\s*)?\))?|"
    r"DOUBLE\s+PRECISION|"
    r"TIMESTAMP\s+WITH(?:OUT)?\s+TIME\s+ZONE|TIMESTAMPTZ|TIMESTAMP|DATE|BIGINT"
)


def _named_scalar_declaration(fragment: str) -> tuple[str, str] | None:
    value = fragment.strip()
    value = re.sub(r"^(?:INOUT|IN|OUT|VARIADIC)\s+", "", value, flags=re.I)
    if re.match(r"^(?:CONSTRAINT|PRIMARY|FOREIGN|UNIQUE|CHECK|EXCLUDE)\b", value, re.I):
        return None
    match = re.match(
        rf'^\s*(?P<field>"?[A-Za-z_][\w$]*"?)\s+'
        rf"(?P<type>{SCALAR_TYPE_PATTERN})(?![\w(])",
        value,
        re.IGNORECASE,
    )
    if not match:
        return None
    field = match.group("field").replace('"', "").lower()
    if "__dynamic__" in field:
        return None
    return (field, _normalize_scalar_type(match.group("type")))


def _sql_scalar_declarations(payload: str) -> list[tuple[str, str]]:
    declarations: list[tuple[str, str]] = []
    identifier = r'(?:"[^"]+"|[A-Za-z_][\w$]*)(?:\s*\.\s*(?:"[^"]+"|[A-Za-z_][\w$]*))?'

    body_patterns = [
        re.compile(
            rf"\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?{identifier}\s*\(",
            re.IGNORECASE,
        ),
        re.compile(r"\bRETURNS\s+TABLE\s*\(", re.IGNORECASE),
    ]
    for pattern in body_patterns:
        for match in pattern.finditer(payload):
            body, _ = _balanced(payload, match.end() - 1)
            for fragment in _split_top_level(body):
                if declaration := _named_scalar_declaration(fragment):
                    declarations.append(declaration)

    callable_pattern = re.compile(
        rf"\bCREATE(?:\s+OR\s+REPLACE)?\s+(?:FUNCTION|PROCEDURE)\s+"
        rf"{identifier}\s*\(",
        re.IGNORECASE,
    )
    for match in callable_pattern.finditer(payload):
        arguments, _ = _balanced(payload, match.end() - 1)
        for fragment in _split_top_level(arguments):
            if declaration := _named_scalar_declaration(fragment):
                declarations.append(declaration)

    alter_patterns = [
        re.compile(
            rf"\bALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?{identifier}"
            rf"[^;]*?\bADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?"
            rf"(?P<field>\"?[A-Za-z_][\w$]*\"?)\s+"
            rf"(?P<type>{SCALAR_TYPE_PATTERN})(?![\w(])",
            re.IGNORECASE | re.DOTALL,
        ),
        re.compile(
            rf"\bALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?{identifier}"
            rf"[^;]*?\bALTER\s+(?:COLUMN\s+)?"
            rf"(?P<field>\"?[A-Za-z_][\w$]*\"?)\s+TYPE\s+"
            rf"(?P<type>{SCALAR_TYPE_PATTERN})(?![\w(])",
            re.IGNORECASE | re.DOTALL,
        ),
    ]
    for pattern in alter_patterns:
        for match in pattern.finditer(payload):
            field = match.group("field").replace('"', "").lower()
            if "__dynamic__" in field:
                continue
            declarations.append(
                (
                    field,
                    _normalize_scalar_type(match.group("type")),
                )
            )

    for match in re.finditer(
        r"\bDECLARE\b(?P<body>.*?)\bBEGIN\b", payload, re.IGNORECASE | re.DOTALL
    ):
        for fragment in match.group("body").split(";"):
            if declaration := _named_scalar_declaration(fragment):
                declarations.append(declaration)

    return declarations


def _ast_scalar_type(node: ast.AST) -> str | None:
    if not isinstance(node, ast.Call):
        return None
    if isinstance(node.func, ast.Attribute):
        type_name = node.func.attr.lower()
    elif isinstance(node.func, ast.Name):
        type_name = node.func.id.lower()
    else:
        return None
    if type_name in {"numeric", "decimal"}:
        values: list[int] = []
        for argument in node.args[:2]:
            try:
                value = ast.literal_eval(argument)
            except (ValueError, TypeError):
                break
            if not isinstance(value, int):
                break
            values.append(value)
        if len(values) == 2:
            return f"numeric({values[0]},{values[1]})"
        if len(values) == 1:
            return f"numeric({values[0]})"
        return "numeric"
    if type_name in {"datetime", "timestamp"}:
        timezone = next(
            (keyword.value for keyword in node.keywords if keyword.arg == "timezone"),
            None,
        )
        try:
            has_timezone = ast.literal_eval(timezone) if timezone else False
        except (ValueError, TypeError):
            has_timezone = False
        return "timestamptz" if has_timezone else "timestamp"
    return {
        "biginteger": "bigint",
        "date": "date",
    }.get(type_name)


def _scalar_declarations() -> list[dict[str, str]]:
    declarations: set[tuple[str, str, str, str]] = set()
    for path in _source_paths():
        relative = path.relative_to(REPO).as_posix()
        payload = _without_sql_comments(_sql_payload(path))
        for field, type_name in _sql_scalar_declarations(payload):
            declarations.add(
                (relative, field, type_name, _scalar_unit(field, type_name))
            )
        epoch_pattern = re.compile(
            r"EXTRACT\s*\(\s*EPOCH\s+FROM\s+(?:NEW\.)?([A-Za-z_][\w$]*)\s*\)",
            re.IGNORECASE,
        )
        for match in epoch_pattern.finditer(payload):
            tail = payload[match.end() : match.end() + 120].lower()
            if "::bigint" not in tail:
                continue
            unit = (
                "nanoseconds_utc"
                if re.search(r"\*\s*(?:1e9|1000000000)", tail)
                else "epoch_seconds"
            )
            declarations.add((relative, match.group(1).lower(), "bigint", unit))
        if path.suffix != ".py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function_name = (
                node.func.attr.lower()
                if isinstance(node.func, ast.Attribute)
                else node.func.id.lower()
                if isinstance(node.func, ast.Name)
                else ""
            )
            candidates: list[tuple[str, ast.AST]] = []
            if function_name == "column" and len(node.args) >= 2:
                try:
                    field = ast.literal_eval(node.args[0])
                except (ValueError, TypeError):
                    field = None
                if isinstance(field, str):
                    candidates.append((field, node.args[1]))
            elif function_name == "alter_column" and len(node.args) >= 2:
                try:
                    field = ast.literal_eval(node.args[1])
                except (ValueError, TypeError):
                    field = None
                if isinstance(field, str):
                    candidates.extend(
                        (field, keyword.value)
                        for keyword in node.keywords
                        if keyword.arg in {"existing_type", "type_"}
                    )
            for field, type_node in candidates:
                if type_name := _ast_scalar_type(type_node):
                    normalized_field = field.lower()
                    declarations.add(
                        (
                            relative,
                            normalized_field,
                            type_name,
                            _scalar_unit(normalized_field, type_name),
                        )
                    )
    return [
        {"source": source, "field": field, "type": type_name, "unit": unit}
        for source, field, type_name, unit in sorted(declarations)
    ]


def _expanded_object_records(inventory: dict[str, Any]) -> list[dict[str, Any]]:
    fields = inventory["record_fields"]
    assert fields == [
        "identity",
        "sources",
        "owner",
        "acl",
        "dependencies",
        "disposition",
    ]
    hashes = _source_hashes()
    expanded: list[dict[str, Any]] = []
    for values in inventory["records"]:
        assert isinstance(values, list) and len(values) == len(fields)
        record = dict(zip(fields, values, strict=True))
        record["sources"] = [
            {"path": path, "sha256": hashes[path]} for path in record["sources"]
        ]
        expanded.append(record)
    return expanded


def _expanded_scalar_records(inventory: dict[str, Any]) -> list[dict[str, str]]:
    fields = inventory["record_fields"]
    assert fields == ["source", "field", "type", "unit"]
    records: list[dict[str, str]] = []
    for values in inventory["records"]:
        assert isinstance(values, list) and len(values) == len(fields)
        records.append(dict(zip(fields, values, strict=True)))
    return records


def _expected_014_provider_bindings() -> list[dict[str, Any]]:
    providers = [
        (
            "table:public.account_reconciliation_runs",
            "alembic/versions/012_accounting_journal.py",
        ),
        (
            "table:public.accounting_epochs",
            "alembic/versions/011_accounting_observation.py",
        ),
        (
            "table:public.accounting_journal_events",
            "alembic/versions/012_accounting_journal.py",
        ),
        (
            "table:public.accounting_pools",
            "alembic/versions/011_accounting_observation.py",
        ),
        (
            "table:public.accounting_postings",
            "alembic/versions/012_accounting_journal.py",
        ),
        ("table:public.equity_snapshots", "postgres/init/27_manager_tables.sql"),
        (
            "table:public.funding_adjustments",
            "postgres/init/18_funding_adjustments.sql",
        ),
        ("table:public.live_trades", "postgres/init/11_trading_ops_schema.sql"),
        (
            "table:public.nt_core_portfolio_snapshots",
            "postgres/init/53_nt_core_portfolio_projection.sql",
        ),
        ("table:public.nui_audit_log", "postgres/init/27_manager_tables.sql"),
        ("table:public.order_events", "postgres/init/17_order_events.sql"),
        ("table:public.strategies", "postgres/init/27_manager_tables.sql"),
        (
            "table:public.strategy_instrument_claims",
            "postgres/init/50_strategy_instrument_claims.sql",
        ),
        (
            "table:public.venue_account_events",
            "alembic/versions/011_accounting_observation.py",
        ),
        (
            "function:public.verified_realized_pnl(text,text,numeric,double precision,"
            "numeric,double precision,numeric,double precision,numeric,double precision,"
            "numeric,double precision,text,integer)",
            "postgres/init/54_verified_realized_pnl_function.sql",
        ),
        (
            "revision:011_accounting_observation",
            "alembic/versions/011_accounting_observation.py",
        ),
        (
            "revision:012_accounting_journal",
            "alembic/versions/012_accounting_journal.py",
        ),
        (
            "revision:013_accounting_transfer_type",
            "alembic/versions/013_accounting_transfer_event_type.py",
        ),
    ]
    hashes = _source_hashes()
    return [
        {
            "identity": identity,
            "sources": [{"path": path, "sha256": hashes[path]}],
        }
        for identity, path in providers
    ]


def _fleet_source_maps() -> tuple[dict[str, str], dict[str, str]]:
    fleet = yaml.safe_load(FLEET.read_text(encoding="utf-8"))
    materials = fleet["materials"]
    init = {
        item["path"]: item["sha256"] for item in materials["postgres_init"]["files"]
    }
    revisions = {
        item["path"]: item["sha256"]
        for item in materials["migrations"]["files"]
        if item["path"].startswith("alembic/versions/")
    }
    return init, revisions


def _assert_exact_hashes(entries: Iterable[dict[str, str]]) -> dict[str, str]:
    resolved = {entry["path"]: entry["sha256"] for entry in entries}
    assert len(resolved) == len(list(entries))
    for relative, expected_hash in resolved.items():
        path = REPO / relative
        assert path.is_file(), relative
        assert _sha256(path) == expected_hash, relative
    return resolved


def _assert_contract_control_plane(contract: dict[str, Any]) -> None:
    assert list(contract) == [
        "schema_version",
        "status",
        "authority",
        "effects",
        "source_sets",
        "revision_graph",
        "head",
        "authority_model",
        "governance_profiles",
        "object_inventory",
        "scalar_inventory",
        "contradictions",
        "fresh_upgrade_split",
        "revision_014_prerequisite_providers",
        "adoption",
        "reader_window",
        "scalar_identities",
        "rollback",
        "future_rehearsal",
    ]
    assert contract["schema_version"] == "nt-v4-pf1-schema-identity-contract/v1"
    assert contract["status"] == "design_only_unexecuted"
    assert contract["authority"] == {
        "task": "V4-PF1.1",
        "requirements": ["DB-01", "FND-007", "V4-1.2"],
        "authorizes": [
            "static design",
            "future isolated restored-copy rehearsal procedure",
        ],
        "does_not_authorize": [
            "DDL",
            "database access",
            "migration execution",
            "runtime access",
            "production adoption",
            "revision 019",
        ],
    }
    assert contract["effects"] == {
        "design_only": True,
        "ddl_executed": False,
        "database_contacted": False,
        "runtime_contacted": False,
        "rehearsal_executed": False,
        "fresh_upgrade_equivalence_claimed": False,
    }
    assert contract["governance_profiles"] == {
        "owners": {
            "cluster_role_identity": (
                "target cluster-role identity profile; catalog attributes and "
                "membership remain unmeasured"
            ),
            "cluster_bootstrap_owner": (
                "target cluster bootstrap profile; installed owner remains unmeasured"
            ),
            "nt_trading_ops_bootstrap_owner": (
                "target nt_trading_ops source-owner profile; restored-copy owner "
                "must be measured"
            ),
            "accounting_owner": (
                "target accounting_owner policy profile inferred from revisions "
                "011-018, not a measured catalog fact"
            ),
            "identity_repair_owner": (
                "target identity_repair_owner policy profile inferred from SQL 58, "
                "not a measured catalog fact"
            ),
        },
        "acls": {
            "role_membership_source_exact": (
                "target role-membership policy; complete statement edges and "
                "catalog state remain unmeasured"
            ),
            "extension_cluster_policy": (
                "target extension policy; ACL and owner require restored-copy "
                "measurement"
            ),
            "bootstrap_grants_with_source_revokes": (
                "target bootstrap policy profile, not an extracted complete "
                "GRANT/REVOKE graph"
            ),
            "marketdata_read_write_profiles": (
                "target marketdata read/write policy profile, not measured catalog ACLs"
            ),
            "accounting_least_privilege": (
                "target accounting least-privilege profile, not an extracted "
                "complete GRANT/REVOKE graph"
            ),
            "identity_repair_least_privilege": (
                "target identity-repair least-privilege profile, not measured "
                "catalog ACLs"
            ),
        },
        "dispositions": {
            "retain_and_measure": (
                "retain only after exact restored-copy identity, owner, and ACL measurement"
            ),
            "adopt_exact_018": (
                "retain at exact 018 and verify protected accounting identity"
            ),
            "retired_at_018": (
                "absent at head 018; downgrade recreation is not adoption authority"
            ),
            "blocked_conflict": (
                "no canonical adoption before a separately approved forward fix"
            ),
            "fresh_only_pending_forward_revision": (
                "fresh-init change has no 001-018 upgrade equivalent and blocks adoption"
            ),
        },
    }

    source_sets = contract["source_sets"]
    assert set(source_sets) == {"postgres_init", "alembic_revisions"}
    assert all(
        set(entry) == {"path", "sha256"}
        for entries in source_sets.values()
        for entry in entries
    )
    canonical_init_order = [
        path.relative_to(REPO).as_posix()
        for path in sorted(
            (REPO / "postgres/init").glob("*.sql"),
            key=lambda path: path.name.encode("utf-8"),
        )
    ]
    assert [entry["path"] for entry in source_sets["postgres_init"]] == (
        canonical_init_order
    )


def test_contract_control_plane_and_init_order_are_mutation_resistant() -> None:
    contract = _contract()
    _assert_contract_control_plane(contract)

    mutations: list[tuple[str, dict[str, Any]]] = []

    adopted = json.loads(json.dumps(contract))
    adopted["status"] = "implemented_adopted"
    mutations.append(("implemented status", adopted))

    production = json.loads(json.dumps(contract))
    production["authority"]["authorizes"].append("production adoption")
    production["authority"]["does_not_authorize"].remove("production adoption")
    mutations.append(("production authorization", production))

    measured = json.loads(json.dumps(contract))
    measured["governance_profiles"]["owners"]["accounting_owner"] = (
        "measured production owner"
    )
    measured["governance_profiles"]["acls"]["accounting_least_privilege"] = (
        "measured production ACL"
    )
    mutations.append(("measured production governance", measured))

    reordered = json.loads(json.dumps(contract))
    init_sources = reordered["source_sets"]["postgres_init"]
    init_sources[0], init_sources[1] = init_sources[1], init_sources[0]
    reordered["authority_model"]["current"]["legacy_init_bundle_sha256"] = (
        hashlib.sha256(
            json.dumps(init_sources, separators=(",", ":"), sort_keys=True).encode()
        ).hexdigest()
    )
    mutations.append(("reordered init with recomputed bundle", reordered))

    unknown = json.loads(json.dumps(contract))
    unknown["conflicting_authorization"] = "production"
    mutations.append(("unknown conflicting field", unknown))

    for label, mutation in mutations:
        try:
            _assert_contract_control_plane(mutation)
        except AssertionError:
            continue
        raise AssertionError(f"contract mutation did not fail closed: {label}")


def test_exact_source_sets_and_linear_revision_graph() -> None:
    contract = _contract()
    source_sets = contract["source_sets"]
    init = _assert_exact_hashes(source_sets["postgres_init"])
    revisions = _assert_exact_hashes(source_sets["alembic_revisions"])
    fleet_init, fleet_revisions = _fleet_source_maps()

    actual_init = {
        path.relative_to(REPO).as_posix()
        for path in (REPO / "postgres/init").glob("*.sql")
    }
    actual_revisions = {
        path.relative_to(REPO).as_posix()
        for path in (REPO / "alembic/versions").glob("*.py")
    }
    assert len(init) == 57
    assert set(init) == actual_init
    assert init == fleet_init
    assert len(revisions) == 18
    assert set(revisions) == actual_revisions
    assert revisions == fleet_revisions

    graph = contract["revision_graph"]
    assert [entry["revision"] for entry in graph] == EXPECTED_REVISIONS
    assert [entry["ordinal"] for entry in graph] == list(range(1, 19))
    assert graph[0]["down_revision"] is None
    assert [entry["down_revision"] for entry in graph[1:]] == EXPECTED_REVISIONS[:-1]
    assert graph[-1]["revision"] == contract["head"]["sole_head"]
    assert contract["head"] == {
        "sole_head": "018_epoch_owned_progress",
        "accepted_reader_head": "018_epoch_owned_progress",
        "reserved_revision": "019",
        "reserved_disposition": "forbidden_without_separate_approval",
    }

    for entry in graph:
        path = REPO / entry["path"]
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        assert _literal_assignment(tree, "revision") == entry["revision"]
        assert _literal_assignment(tree, "down_revision") == entry["down_revision"]
        assert entry["sha256"] == revisions[entry["path"]]


def test_full_source_derived_object_inventory_has_governance_per_identity() -> None:
    contract = _contract()
    inventory = contract["object_inventory"]
    discovered = _declared_objects()
    expected_records = _expected_object_records()
    canonical_projection = json.dumps(
        discovered, separators=(",", ":"), sort_keys=True
    ).encode()
    assert inventory["identity_count"] == len(discovered)
    assert inventory["identity_count"] == 597
    assert (
        inventory["source_projection_sha256"]
        == hashlib.sha256(canonical_projection).hexdigest()
    )
    assert inventory["per_object_fields"] == [
        "identity",
        "sources",
        "owner",
        "acl",
        "dependencies",
        "disposition",
    ]
    assert _expanded_object_records(inventory) == expected_records
    records_projection = json.dumps(
        expected_records, separators=(",", ":"), sort_keys=True
    ).encode()
    assert inventory["records_sha256"] == hashlib.sha256(records_projection).hexdigest()
    assert inventory["catalog_scope"] == {
        "source_declared_identities_inventoried": True,
        "implicit_or_generated_catalog_identities_inventoried": False,
        "future_restored_copy_check": (
            "enumerate every catalog identity, owner, ACL, dependency, and implicit "
            "object; fail closed on every unexplained identity"
        ),
    }
    profiles = contract["governance_profiles"]
    records = _expanded_object_records(inventory)
    assert len({entry["identity"] for entry in records}) == len(records)
    for entry in records:
        assert set(entry) == {
            "identity",
            "sources",
            "owner",
            "acl",
            "dependencies",
            "disposition",
        }
        assert entry["owner"] in profiles["owners"]
        assert entry["acl"] in profiles["acls"]
        assert isinstance(entry["dependencies"], list) and entry["dependencies"]
        assert entry["disposition"] in profiles["dispositions"]
        assert entry["identity"] in discovered

    by_identity = {entry["identity"]: entry for entry in records}
    assert by_identity["table:public.ab_test_results"]["disposition"] == (
        "blocked_conflict"
    )
    assert by_identity["table:public.accounting_journal_events"]["owner"] == (
        "accounting_owner"
    )
    assert by_identity[
        "function:public.append_accounting_journal_event(uuid,bigint,text,text,text,"
        "numeric,text,uuid,timestamptz,jsonb)"
    ]["acl"] == ("accounting_least_privilege")
    assert by_identity["table:public.strategy_restart_drawdown_events"][
        "disposition"
    ] == ("fresh_only_pending_forward_revision")
    assert by_identity["table:public.reconciliation_identity_repairs"]["owner"] == (
        "identity_repair_owner"
    )
    for retired in (
        "table:public.backtest_results",
        "table:public.queue_fill_alerts",
        "table:public.order_book_snapshots",
        "table:public.command_log",
        "table:public.commands",
        "table:public.order_attempts",
    ):
        assert by_identity[retired]["disposition"] == "retired_at_018"


def test_manifest_has_one_explicit_exact_record_for_every_identity() -> None:
    inventory = _contract()["object_inventory"]
    records = _expanded_object_records(inventory)
    expected = _expected_object_records()

    assert len(records) == inventory["identity_count"]
    assert {record["identity"] for record in records} == set(_declared_objects())
    assert records == expected
    assert all(
        "(" in identity
        for identity in {
            record["identity"]
            for record in records
            if record["identity"].startswith(("function:", "procedure:"))
        }
    )
    assert all(
        "#" in record["identity"]
        for record in records
        if record["identity"].startswith(("constraint:", "index:", "trigger:"))
    )
    assert "table:public.if" not in {record["identity"] for record in records}
    assert "table:public.owner" not in {record["identity"] for record in records}


def test_nested_sqlalchemy_create_table_constraints_are_relation_qualified() -> None:
    expected_sources = {
        "constraint:public.accounting_pools#uq_accounting_pool_key": [
            "alembic/versions/011_accounting_observation.py"
        ],
        "constraint:public.accounting_epochs#uq_accounting_epoch_id_pool": [
            "alembic/versions/011_accounting_observation.py"
        ],
        "constraint:public.accounting_ingestion_watermarks#pk_accounting_ingestion_watermarks": [
            "alembic/versions/011_accounting_observation.py",
            "alembic/versions/018_epoch_owned_accounting_progress.py",
        ],
        "constraint:public.accounting_journal_events#fk_accounting_journal_event_epoch_pool": [
            "alembic/versions/012_accounting_journal.py"
        ],
        "constraint:public.accounting_journal_events#ck_accounting_journal_currency": [
            "alembic/versions/012_accounting_journal.py"
        ],
        "constraint:public.strategy_capital_allocations#uq_strategy_capital_allocation_version": [
            "alembic/versions/014_extend_strategy_accounting.py"
        ],
        "constraint:public.capital_reservations#uq_capital_reservations_request": [
            "alembic/versions/016_fixed_capital_reservations.py"
        ],
        "constraint:public.strategy_entry_authority_evidence#ck_strategy_entry_authority_allocation": [
            "alembic/versions/016_fixed_capital_reservations.py"
        ],
    }
    discovered = _declared_objects()
    assert {identity: discovered.get(identity) for identity in expected_sources} == (
        expected_sources
    )
    assert not any(
        identity.endswith("#none") or "__dynamic__" in identity
        for identity in discovered
    )

    by_identity = {
        record["identity"]: record
        for record in _expanded_object_records(_contract()["object_inventory"])
    }
    for identity, sources in expected_sources.items():
        relation = identity.split(":", maxsplit=1)[1].split("#", maxsplit=1)[0]
        assert by_identity[identity]["dependencies"] == [
            *[f"source:{source}" for source in sources],
            f"relation:{relation}",
        ]


def test_directional_lifecycle_marks_dropped_two_arg_projection_absent() -> None:
    inventory = _contract()["object_inventory"]
    by_identity = {
        record["identity"]: record for record in _expanded_object_records(inventory)
    }
    identity = "function:public.strategy_capital_pnl_summary(text,date)"

    assert by_identity[identity]["disposition"] == "retired_at_018"
    assert inventory["lifecycle_model"] == {
        "scope": "function_and_procedure_overloads",
        "operation_order": "locked_postgres_init_then_alembic_upgrade_001_through_018",
        "directions": ["create", "replace", "alter", "drop"],
        "head_presence_rule": "last_effective_create_or_drop",
        "unknown_state": "fail_closed_not_adoptable",
        "projection_sha256": hashlib.sha256(
            json.dumps(
                _object_lifecycle_projection(), separators=(",", ":"), sort_keys=True
            ).encode()
        ).hexdigest(),
    }
    assert _object_lifecycle_projection()[identity] == {
        "last_operation": "drop",
        "last_source": "alembic/versions/014_extend_strategy_accounting.py",
        "head_presence": "absent",
    }


def test_018_pure_helper_sql_drives_final_callable_lifecycle(monkeypatch: Any) -> None:
    path = REPO / "alembic/versions/018_epoch_owned_accounting_progress.py"
    relative = path.relative_to(REPO).as_posix()
    identities = {
        "function:public.append_accounting_journal_event_016_inner(uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb)",
        "function:public.read_accounting_spot_universe_coverage(uuid,jsonb)",
        "function:public.read_accounting_manager_health()",
    }
    fragments = _alembic_upgrade_sql(path)
    projection = _object_lifecycle_projection()
    for identity in identities:
        assert projection[identity] == {
            "last_operation": "replace",
            "last_source": relative,
            "head_presence": "present",
        }
    assert all(
        any(
            identity.split(":", maxsplit=1)[1].split("(", maxsplit=1)[0] in sql
            for sql in fragments
        )
        for identity in identities
    )

    original_read_text = Path.read_text
    original = original_read_text(path, encoding="utf-8")
    mutated = original.replace(
        "    op.execute(_manager_health(epoch_owned=True))\n", "", 1
    )
    assert mutated != original

    def read_text(candidate: Path, *args: Any, **kwargs: Any) -> str:
        if candidate == path:
            return mutated
        return original_read_text(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    mutated_fragments = _alembic_upgrade_sql(path)
    assert not any(
        "CREATE OR REPLACE FUNCTION public.read_accounting_manager_health" in sql
        for sql in mutated_fragments
    )


def test_numeric_and_time_inventory_is_exact_and_field_source_scoped() -> None:
    scalar_inventory = _contract()["scalar_inventory"]
    records = _expanded_scalar_records(scalar_inventory)
    expected = _scalar_declarations()

    assert records == expected
    assert scalar_inventory["record_count"] == len(expected)
    projection = json.dumps(expected, separators=(",", ":"), sort_keys=True).encode()
    assert scalar_inventory["records_sha256"] == hashlib.sha256(projection).hexdigest()
    assert all(set(record) == {"source", "field", "type", "unit"} for record in records)
    assert {record["type"] for record in records} == {
        "double precision",
        "numeric",
        "numeric(12,8)",
        "numeric(38,18)",
        "numeric(30,12)",
        "numeric(20,8)",
        "numeric(9,6)",
        "timestamptz",
        "date",
        "bigint",
    }
    assert {record["unit"] for record in records} >= {
        "nanoseconds_utc",
        "epoch_seconds",
        "utc_instant",
        "calendar_date",
    }
    assert scalar_inventory["absent_type_assertions"] == ["timestamp_without_time_zone"]
    assert "timestamp" not in {record["type"] for record in records}


def test_scalar_inventory_uses_declaration_context_and_explicit_time_units() -> None:
    scalar_inventory = _contract()["scalar_inventory"]
    records = _expanded_scalar_records(scalar_inventory)
    pseudo_fields = {
        "as",
        "returns",
        "return",
        "type",
        "added",
        "precise",
        "exact",
    }
    assert not ({record["field"] for record in records} & pseudo_fields)
    assert scalar_inventory["parser"] == {
        "contexts": [
            "create_table_columns",
            "alter_table_add_or_type_columns",
            "function_arguments",
            "returns_table_columns",
            "plpgsql_declare_variables",
            "alembic_column_operations",
        ],
        "free_text_keyword_pair_regex": "forbidden",
        "unknown_time_unit": "fail_closed",
    }
    expected_units = {
        "entry_ts": {"type": "bigint", "unit": "nanoseconds_utc"},
        "exit_ts": {"type": "bigint", "unit": "nanoseconds_utc"},
        "ts_event": {"type": "bigint", "unit": "nanoseconds_utc"},
        "ts_init": {"type": "bigint", "unit": "nanoseconds_utc"},
        "ts_opened": {"type": "bigint", "unit": "nanoseconds_utc"},
        "ts_closed": {"type": "bigint", "unit": "nanoseconds_utc"},
        "ts_calculated": {"type": "bigint", "unit": "nanoseconds_utc"},
        "ts_event_ns": {"type": "bigint", "unit": "nanoseconds_utc"},
        "intent_time_ns": {"type": "bigint", "unit": "nanoseconds_utc"},
        "p_funding_timestamp_ns": {
            "type": "bigint",
            "unit": "nanoseconds_utc",
        },
        "p_observed_at_ns": {"type": "bigint", "unit": "nanoseconds_utc"},
        "quantity_at_ns": {"type": "bigint", "unit": "nanoseconds_utc"},
        "entry_ts_ns": {"type": "bigint", "unit": "nanoseconds_utc"},
        "exit_ts_ns": {"type": "bigint", "unit": "nanoseconds_utc"},
        "ts_ns": {"type": "bigint", "unit": "nanoseconds_utc"},
        "now_ns": {"type": "numeric", "unit": "nanoseconds_utc"},
        "received_ns": {"type": "numeric", "unit": "nanoseconds_utc"},
        "same_side_ts": {"type": "numeric", "unit": "nanoseconds_utc"},
    }
    assert scalar_inventory["explicit_absolute_instant_unit_map"] == expected_units
    for field, evidence in expected_units.items():
        matches = [
            record
            for record in records
            if record["field"] == field and record["type"] == evidence["type"]
        ]
        assert matches, field
        assert {record["unit"] for record in matches} == {evidence["unit"]}
    try:
        _scalar_unit("unclassified_temporal_value", "bigint")
    except AssertionError:
        pass
    else:
        raise AssertionError("ambiguous bigint time semantics must fail closed")


def test_same_side_ts_numeric_is_bound_to_nanoseconds_by_source_semantics() -> None:
    source = (
        REPO / "postgres" / "init" / "58_reconciliation_identity_repair.sql"
    ).read_text(encoding="utf-8")
    assert re.search(
        r"min\s*\(\s*\(raw_report\.value->>'ts_last'\)::NUMERIC\s*\)\s*"
        r"INTO\s+same_side_report_count,\s*same_side_id,\s*"
        r"same_side_quantity,\s*same_side_ts",
        source,
        re.IGNORECASE | re.DOTALL,
    )
    assert re.search(
        r"\(p_readiness_receipt->>'report_observed_at_ns'\)::NUMERIC\s*"
        r"IS\s+DISTINCT\s+FROM\s+same_side_ts",
        source,
        re.IGNORECASE | re.DOTALL,
    )

    scalar_inventory = _contract()["scalar_inventory"]
    assert scalar_inventory["explicit_absolute_instant_unit_map"]["same_side_ts"] == {
        "type": "numeric",
        "unit": "nanoseconds_utc",
    }
    matches = [
        record
        for record in _expanded_scalar_records(scalar_inventory)
        if record["source"] == "postgres/init/58_reconciliation_identity_repair.sql"
        and record["field"] == "same_side_ts"
        and record["type"] == "numeric"
    ]
    assert matches == [
        {
            "source": "postgres/init/58_reconciliation_identity_repair.sql",
            "field": "same_side_ts",
            "type": "numeric",
            "unit": "nanoseconds_utc",
        }
    ]


def test_unknown_numeric_temporal_declarations_fail_closed() -> None:
    for type_name in ("numeric", _normalize_scalar_type("DECIMAL(30,12)")):
        try:
            _scalar_unit("unclassified_temporal_value", type_name)
        except AssertionError:
            continue
        raise AssertionError(f"ambiguous {type_name} time semantics must fail closed")


def test_scalar_grammar_is_precision_complete_and_temporal_aliases_fail_closed() -> (
    None
):
    assert _named_scalar_declaration("amount NUMERIC(30)") == (
        "amount",
        "numeric(30)",
    )
    assert _named_scalar_declaration("amount DECIMAL(20, 8)") == (
        "amount",
        "numeric(20,8)",
    )
    assert _named_scalar_declaration("created_at DOUBLE PRECISION") == (
        "created_at",
        "double precision",
    )
    assert _scalar_unit("amount", "numeric(30)") == "decimal_precision_30"
    assert _scalar_unit("created_at", "double precision") == (
        "legacy_epoch_seconds_compatibility_non_authoritative"
    )

    ambiguous = [
        ("observed_at", "numeric"),
        ("created_at", "numeric(30,12)"),
        ("event_time_ms", "bigint"),
        ("event_time_us", "numeric(30)"),
        ("hold_duration", "bigint"),
        ("event_timestamp", "numeric"),
        ("unknown_epoch", "double precision"),
    ]
    for field, type_name in ambiguous:
        try:
            _scalar_unit(field, type_name)
        except AssertionError:
            continue
        raise AssertionError(f"ambiguous temporal unit accepted: {field} {type_name}")

    scalar_inventory = _contract()["scalar_inventory"]
    assert scalar_inventory["double_precision_policy"] == {
        "authority": "non_authoritative_compatibility_only",
        "epoch_seconds_unit": ("legacy_epoch_seconds_compatibility_non_authoritative"),
        "other_values_unit": "legacy_double_precision_non_authoritative",
        "unknown_temporal_unit": "fail_closed",
    }
    assert scalar_inventory["legacy_epoch_second_fields"] == sorted(
        LEGACY_EPOCH_SECOND_FIELDS
    )
    assert scalar_inventory["explicit_non_temporal_units"] == [
        {
            "field": "epoch_baseline",
            "type": "numeric(38,18)",
            "unit": "decimal_precision_38_scale_18",
        }
    ]
    records = _expanded_scalar_records(scalar_inventory)
    legacy_records = [
        record
        for record in records
        if record["type"] == "double precision" and record["field"] == "created_at"
    ]
    assert legacy_records
    assert {record["unit"] for record in legacy_records} == {
        "legacy_epoch_seconds_compatibility_non_authoritative"
    }


def test_duration_units_are_source_proven_and_ambiguous_aliases_fail_closed() -> None:
    duration_source = (
        REPO / "postgres" / "init" / "19_precision_and_position_fields.sql"
    ).read_text(encoding="utf-8")
    hold_source = (REPO / "postgres" / "init" / "13_nui_consolidation.sql").read_text(
        encoding="utf-8"
    )
    lease_source = (
        REPO / "postgres" / "init" / "58_reconciliation_identity_repair.sql"
    ).read_text(encoding="utf-8")

    assert re.search(
        r"duration_ns\s+BIGINT;\s+-- precise hold time in nanoseconds",
        duration_source,
        re.IGNORECASE,
    )
    assert re.search(
        r"hold_hours\s*=\s*EXTRACT\(EPOCH FROM \(exit_ts - entry_ts\)\)\s*/\s*3600\.0",
        hold_source,
        re.IGNORECASE,
    )
    assert re.search(
        r"lease_expires_ts\s*=\s*claim_epoch\s*\+\s*p_lease_seconds",
        lease_source,
        re.IGNORECASE,
    )

    assert _scalar_unit("duration_ns", "bigint") == "nanoseconds_duration"
    assert _scalar_unit("hold_duration_ns", "bigint") == "nanoseconds_duration"
    assert _scalar_unit("hold_hours", "double precision") == "duration_hours"
    assert _scalar_unit("p_lease_seconds", "double precision") == "duration_seconds"

    ambiguous = [
        ("deadline", "bigint"),
        ("valid_until", "numeric"),
        ("timeout_seconds", "double precision"),
        ("latency_millis", "bigint"),
        ("retry_hours", "numeric(30)"),
        ("request_latency", "double precision"),
        ("unclassified_ns", "bigint"),
        ("duration_ns", "numeric"),
        ("hold_hours", "bigint"),
        ("p_lease_seconds", "numeric(30)"),
    ]
    for field, type_name in ambiguous:
        try:
            _scalar_unit(field, type_name)
        except AssertionError:
            continue
        raise AssertionError(f"ambiguous temporal unit accepted: {field} {type_name}")

    scalar_inventory = _contract()["scalar_inventory"]
    assert scalar_inventory["explicit_duration_unit_map"] == {
        "duration_ns": {"type": "bigint", "unit": "nanoseconds_duration"},
        "hold_duration_ns": {
            "type": "bigint",
            "unit": "nanoseconds_duration",
        },
        "hold_hours": {"type": "double precision", "unit": "duration_hours"},
        "p_lease_seconds": {
            "type": "double precision",
            "unit": "duration_seconds",
        },
    }
    assert scalar_inventory["unit_classes"] == {
        "absolute_instant": ["nanoseconds_utc", "utc_instant"],
        "duration": [
            "duration_hours",
            "duration_seconds",
            "nanoseconds_duration",
        ],
    }


def test_general_temporal_tokens_fail_closed_without_exact_source_binding() -> None:
    ambiguous = [
        ("retention_days", "bigint"),
        ("cooldown_minutes", "numeric"),
        ("elapsed_micros", "numeric(30)"),
        ("event_nanos", "bigint"),
        ("lease_expiry", "double precision"),
        ("valid_since", "numeric(30,12)"),
        ("cache_ttl", "bigint"),
        ("max_age", "numeric"),
        ("request_timeout_secs", "bigint"),
        ("processing_hour", "numeric"),
        ("observed_time", "double precision"),
        ("effective_date", "bigint"),
    ]
    for field, type_name in ambiguous:
        try:
            _scalar_unit(field, type_name)
        except AssertionError:
            continue
        raise AssertionError(f"ambiguous temporal unit accepted: {field} {type_name}")

    safe_non_temporal = [
        ("candidate_version", "bigint", "integer_count_or_identifier"),
        (
            "estimated_fee",
            "double precision",
            "legacy_double_precision_non_authoritative",
        ),
        ("leverage", "numeric", "arbitrary_precision_decimal"),
        (
            "minimum_quantity",
            "numeric(30,12)",
            "decimal_precision_30_scale_12",
        ),
        ("message_count", "bigint", "integer_count_or_identifier"),
        ("update_count", "bigint", "integer_count_or_identifier"),
    ]
    for field, type_name, expected_unit in safe_non_temporal:
        assert _scalar_unit(field, type_name) == expected_unit

    assert _contract()["scalar_inventory"]["ambiguous_temporal_detection"] == {
        "boundary": "whole_underscore_delimited_token",
        "field_shapes": [
            "^ts_",
            "_ts$",
            "_opened$",
            "_closed$",
            "_calculated$",
            "_received$",
            "_at$",
        ],
        "unit_families": ["nano", "micro", "milli", "sec", "min", "hour", "day"],
        "unit_aliases": {"ns": "nano", "us": "micro", "ms": "milli"},
        "semantic_families": [
            "ts",
            "now",
            "elapsed",
            "expiry_or_expires",
            "since",
            "until",
            "deadline",
            "timeout",
            "latency",
            "ttl",
            "age",
            "duration",
            "timestamp",
            "time",
            "date",
            "epoch_or_epochs",
            "temporal",
        ],
        "resolution": (
            "native_temporal_type_or_exact_field_type_binding_else_fail_closed"
        ),
    }


def test_static_governance_evidence_scope_does_not_claim_catalog_completeness() -> None:
    inventory = _contract()["object_inventory"]

    assert inventory["evidence_scope"] == {
        "identity_and_body_hashes": "complete_for_locked_source_declarations",
        "dependency_edges": "source_and_parent_relation_only",
        "complete_dependency_graph_claimed": False,
        "owner_acl_values": "target_policy_profiles_not_measured_catalog_facts",
        "complete_owner_acl_claimed": False,
        "catalog_confirmation": "future_isolated_restored_copy_fail_closed",
    }


def test_dual_authority_and_014_provider_bindings_are_exact() -> None:
    contract = _contract()
    authority = contract["authority_model"]
    source_sets = contract["source_sets"]
    init_projection = json.dumps(
        source_sets["postgres_init"], separators=(",", ":"), sort_keys=True
    ).encode()
    revision_projection = json.dumps(
        source_sets["alembic_revisions"], separators=(",", ":"), sort_keys=True
    ).encode()
    fleet = yaml.safe_load(FLEET.read_text(encoding="utf-8"))
    assert authority == {
        "historical_baseline": {
            "commit": "8dcbae92e2f9273dcd1253f62818c4dbcdbe8f7e",
            "tree": "650fa1b48f688030abe0577550a69f1380710785",
            "postgres_init_tree": "91acc23c0d837c53f8fabde04935b3a24d850dea",
            "alembic_versions_tree": "28b08db8075e3d451ff7ba35e478aaf2d3be2df5",
            "baseline_path": "alembic/versions/001_baseline.py",
            "baseline_blob": "aae41fd462ef2f147d025e9d3c381212c7e661a5",
            "baseline_sha256": "e3366086233432f351f24626ea4e8797ab882de116a6371c2508fd9f99a1107f",
            "role": "historical_frozen_init_claim_only",
        },
        "current": {
            "commit": "b73eb8a54ec4bf3be64b240f77292366b5d72886",
            "tree": "e3fba877c83ca3158aafb6c7f1339ca89b372816",
            "postgres_init_tree": "38b894bd954a567b7dceb0b9f9cfd2f6b523318b",
            "alembic_versions_tree": "9dbcd3e95cd5f92d9f74f092609ce0beb57600c3",
            "lock_path": "config/v4/fleet.lock.yaml",
            "composition": "locked_legacy_init_prerequisite_bundle_plus_linear_alembic",
            "legacy_init_count": 57,
            "legacy_init_bundle_sha256": hashlib.sha256(init_projection).hexdigest(),
            "alembic_revision_count": 18,
            "alembic_revision_bundle_sha256": hashlib.sha256(
                revision_projection
            ).hexdigest(),
            "adoption_authorized": False,
        },
        "resolution": (
            "current locked legacy-init prerequisites plus Alembic 001-018 supersede "
            "the historical frozen-init claim as design authority, without authorizing adoption"
        ),
    }
    assert authority["current"]["commit"] == fleet["sources"]["platform"]["commit"]
    assert authority["current"]["tree"] == fleet["sources"]["platform"]["tree"]
    assert contract["revision_014_prerequisite_providers"] == (
        _expected_014_provider_bindings()
    )


def test_no_current_adoption_state_is_allowed() -> None:
    adoption = _contract()["adoption"]

    assert adoption["allowed_adoption_states"] == []
    assert adoption["future_candidate"] == (
        "isolated_restored_copy_exact_018_identity_verified"
    )
    assert "exact_018_current_or_production" in adoption["blocked_states"]


def test_known_source_contradictions_and_014_prerequisites_fail_closed() -> None:
    contract = _contract()
    contradictions = contract["contradictions"]
    assert contradictions["frozen_init"] == {
        "claim_source": "alembic/versions/001_baseline.py",
        "claim": "postgres/init is frozen after baseline",
        "contradicting_sources": [
            "postgres/init/57_restart_drawdown_baselines.sql",
            "postgres/init/58_reconciliation_identity_repair.sql",
        ],
        "resolution": "unresolved_block_adoption_until_forward_revisions_exist",
    }
    assert contradictions["ab_test_results"] == {
        "identity": "table:public.ab_test_results",
        "source_01_seed_unique": False,
        "source_06_seed_unique": True,
        "sources": [
            "postgres/init/01_schema.sql",
            "postgres/init/06_ml_tables.sql",
        ],
        "resolution": "fail_closed_no_canonical_shape_until_forward_fix",
    }
    assert contract["fresh_upgrade_split"] == {
        "fresh_only_sources": [
            "postgres/init/57_restart_drawdown_baselines.sql",
            "postgres/init/58_reconciliation_identity_repair.sql",
        ],
        "upgrade_equivalents": [],
        "equivalence_state": "not_proven",
        "adoption_effect": "blocked",
    }

    for provider in contract["revision_014_prerequisite_providers"]:
        assert provider["sources"]
        for source in provider["sources"]:
            assert _sha256(REPO / source["path"]) == source["sha256"]


def test_adoption_reader_numeric_time_and_rollback_contracts_are_exact() -> None:
    contract = _contract()
    assert contract["adoption"] == {
        "allowed_adoption_states": [],
        "future_candidate": "isolated_restored_copy_exact_018_identity_verified",
        "future_candidate_status": "not_authorized_and_not_rehearsed",
        "blocked_states": [
            "database_unreachable",
            "identity_unknown",
            "empty_or_unversioned",
            "head_001_through_017",
            "head_019_or_later",
            "multiple_heads",
            "source_or_catalog_drift",
            "owner_or_acl_drift",
            "fresh_upgrade_non_equivalence",
            "exact_018_current_or_production",
            "restored_copy_without_separate_authorization",
        ],
        "blind_stamp": "forbidden",
        "all_init_replay_after_adoption": "forbidden",
        "future_apply_order": "read_only_preflight_then_exact_forward_revisions_only",
    }
    assert contract["reader_window"] == {
        "accepted_heads": ["018_epoch_owned_progress"],
        "scope": "reader_compatibility_only_not_adoption",
        "later_head_policy": "separate_approval_and_restored_copy_rehearsal_required",
        "application_policy": "readers_remain_on_exact_018_contract_until_that_gate",
    }
    assert contract["scalar_identities"] == {
        "authoritative_money": "numeric(38,18)",
        "legacy_operational_money": "numeric(20,8)",
        "allocation_percent": "numeric(9,6)",
        "database_instant": "timestamptz",
        "native_event_clock": "bigint_nanoseconds_utc",
        "risk_day_boundary": "Asia/Dubai_explicit_only",
        "floating_point_authority": "forbidden",
    }
    rollback = contract["rollback"]
    assert rollback["populated_downgrade"] == "refuse"
    assert rollback["generic_alembic_downgrade"] == "forbidden"
    assert (
        rollback["historical_sql_rollback_directory"] == "quarantined_not_v4_authority"
    )
    assert rollback["recovery"] == (
        "forward_fix_plus_reader_binary_rollback_after_compatibility_proof"
    )
    assert rollback["guarded_revisions"] == ["011", "012", "014", "016", "017", "018"]


def test_rehearsal_is_future_isolated_and_explicitly_unexecuted() -> None:
    contract = _contract()
    effects = contract["effects"]
    assert effects == {
        "design_only": True,
        "ddl_executed": False,
        "database_contacted": False,
        "runtime_contacted": False,
        "rehearsal_executed": False,
        "fresh_upgrade_equivalence_claimed": False,
    }
    rehearsal = contract["future_rehearsal"]
    assert rehearsal["status"] == "unexecuted_procedure_only"
    assert rehearsal["target"] == "isolated_restored_copy_only"
    assert rehearsal["production_target_forbidden"] is True
    assert rehearsal["commands"] == [
        "pg_restore --exit-on-error --single-transaction --dbname=$ISOLATED_COPY_DB $RESTORED_COPY",
        "alembic -c alembic/alembic.ini current --verbose",
        "alembic -c alembic/alembic.ini heads --verbose",
        "alembic -c alembic/alembic.ini upgrade 018_epoch_owned_progress",
    ]


def test_contract_test_ast_has_no_effect_capability() -> None:
    source = Path(__file__).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=__file__)
    forbidden_imports = {
        "alembic",
        "asyncpg",
        "docker",
        "psycopg",
        "psycopg2",
        "requests",
        "socket",
        "sqlalchemy",
        "subprocess",
        "urllib",
    }
    forbidden_calls = {
        "connect",
        "create_engine",
        "exec",
        "execute",
        "Popen",
        "run",
        "system",
        "urlopen",
    }
    imported: set[str] = set()
    called: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(
                alias.name.split(".", maxsplit=1)[0] for alias in node.names
            )
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".", maxsplit=1)[0])
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                called.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                called.add(node.func.attr)
    assert not (imported & forbidden_imports)
    assert not (called & forbidden_calls)


def test_ci_conditionally_selects_this_static_contract() -> None:
    workflow = yaml.safe_load(CI.read_text(encoding="utf-8"))
    migration = workflow["jobs"]["test"]
    step = next(
        item
        for item in migration["steps"]
        if item.get("name") == "Run V4 governance and fleet source-lock contracts"
    )
    command = step["run"]
    assert 'schema_adoption_test="tests/v4/test_schema_adoption_contract.py"' in command
    assert 'if [[ -f "$schema_adoption_test" ]]; then' in command
    assert 'governance_contracts+=("$schema_adoption_test")' in command
    assert '"${governance_contracts[@]}"' in command
    assert "docker" not in command.lower()
    assert "alembic" not in command.lower()
    assert "postgres" not in command.lower()
