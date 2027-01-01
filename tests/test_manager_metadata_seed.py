"""INT-017: inspect the startup path without importing Manager or running SQL."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "nui" / "manager"
SEED = "_seed_nui_metadata_baseline"
MANAGER = (ROOT / "manager.py").read_text(encoding="utf-8")
HELPERS = (ROOT / "helpers.py").read_text(encoding="utf-8")


def _function(tree, name, kind=ast.FunctionDef):
    (fn,) = [node for node in tree.body if isinstance(node, kind) and node.name == name]
    if name == SEED:
        assert not fn.decorator_list and not ast.unparse(fn.args)
        assert not any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(fn))
    return fn


def _bindings(tree, name):
    """Reject competing lexical bindings, even in nested startup branches."""
    for node in ast.walk(tree):
        if isinstance(node, ast.alias):
            assert node.name != "*"
            bound = node.asname or node.name.partition(".")[0]
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            bound = node.id
        elif isinstance(node, ast.arg):
            bound = node.arg
        elif isinstance(node, ast.MatchMapping):
            bound = node.rest
        else:
            bound = getattr(node, "name", None)
        if bound == name:
            yield node


def test_lifespan_seeds_before_yield():
    tree = ast.parse(MANAGER)
    lifespan = _function(tree, "lifespan", ast.AsyncFunctionDef)
    assert list(_bindings(tree, "lifespan")) == [lifespan]
    assert ast.unparse(lifespan.args) == "app: FastAPI"
    exits = [n for n in ast.walk(lifespan) if isinstance(n, (ast.Yield, ast.Return, ast.Raise))]
    assert len(exits) == 1 and isinstance(exits[0], ast.Yield)
    assert [ast.unparse(d) for d in lifespan.decorator_list] == ["asynccontextmanager"]
    (app,) = [n.value for n in tree.body if isinstance(n, ast.Assign)
              and [ast.unparse(t) for t in n.targets] == ["app"]]
    assert isinstance(app, ast.Call) and ast.unparse(app.func) == "FastAPI"
    assert [ast.unparse(k.value) for k in app.keywords if k.arg == "lifespan"] == ["lifespan"]
    startup = []
    for stmt in lifespan.body:
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Yield):
            break
        startup.append(ast.unparse(stmt))
    else:
        raise AssertionError("lifespan must yield")
    assert startup.count(f"{SEED}()") == 1


def test_seed_wrapper_delegates_to_imported_helper():
    tree = ast.parse(MANAGER)
    (delegate,) = [
        alias
        for node in tree.body if isinstance(node, ast.ImportFrom)
        if node.level == 1 and node.module == "helpers"
        for alias in node.names if alias.name == SEED and alias.asname == f"{SEED}_impl"
    ]
    assert list(_bindings(tree, SEED + "_impl")) == [delegate]
    wrapper = _function(tree, SEED)
    assert list(_bindings(tree, SEED)) == [wrapper]
    body = wrapper.body[1:] if ast.get_docstring(wrapper) is not None else wrapper.body
    assert [ast.unparse(stmt) for stmt in body] == [
        "_baseline_keys = ('schema_version', 'kill_switch', 'maintenance_mode', 'telegram_enabled')",
        "_ = _baseline_keys",
        f"{SEED}_impl()",
    ]


def test_seed_inserts_missing_system_defaults_then_commits():
    tree = ast.parse(HELPERS)
    seed = _function(tree, SEED)
    assert list(_bindings(tree, SEED)) == [seed]
    body = seed.body[1:] if ast.get_docstring(seed) is not None else seed.body
    manager_import, baseline, attempt = body
    assert ast.unparse(manager_import) == "from nui.manager import manager as _mgr"
    assert [ast.unparse(t) for t in baseline.targets] == ["baseline"]
    assert ast.literal_eval(baseline.value) == [
        ("schema_version", "1.0"),
        ("kill_switch", "false"),
        ("maintenance_mode", "false"),
        ("telegram_enabled", "true"),
        ("market_direction", "neutral"),
        ("portfolio_stats_interval_s", "300"),
        ("regime_classify_interval_h", "4"),
    ]
    assert isinstance(attempt, ast.Try)
    transaction = attempt.body[0]
    assert isinstance(transaction, ast.With)
    assert [ast.unparse(item) for item in transaction.items] == ["_mgr.get_db() as db"]
    loop, commit = transaction.body
    assert isinstance(loop, ast.For) and ast.unparse(loop.iter) == "baseline"
    assert not loop.orelse
    assert ast.unparse(loop.target) == "(key, default)"
    (statement,) = loop.body
    assert isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call)
    call = statement.value
    assert ast.unparse(call.func) == "db.execute" and not call.keywords
    sql, params = call.args
    assert isinstance(sql, ast.Constant)
    assert " ".join(sql.value.split()) == (
        "INSERT INTO metadata (strategy_id, key, value, updated_at) "
        "VALUES ('__system__', ?, ?, ?) ON CONFLICT(strategy_id, key) DO NOTHING"
    )
    assert ast.unparse(params) == "(key, default, datetime.now(timezone.utc))"
    assert ast.unparse(commit) == "db.commit()"
