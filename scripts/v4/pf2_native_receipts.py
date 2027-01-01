"""Observe the lightweight governance run and its 17 paired native cases."""

import ast
import atexit
import csv
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import sysconfig
from base64 import urlsafe_b64encode
from collections import Counter
from email.parser import BytesHeaderParser
from functools import wraps
from importlib import metadata
from importlib.machinery import EXTENSION_SUFFIXES, ExtensionFileLoader, NamespaceLoader, PathFinder
from importlib.util import find_spec
from itertools import islice
from pathlib import Path
from tempfile import TemporaryFile
from types import CodeType, FunctionType, ModuleType

import pytest
from _pytest.assertion.rewrite import rewrite_asserts


MODULE = "tests/v4/test_pf2_native_host.py"
# Reviewed lightweight selection, including the exact native exceptions.
# Hash each full sorted node ID followed by LF, without emitting parameters.
GOVERNANCE = (6909, "b5d0bc5e054ade42659be8719d258e0de1035197f012139a5b93ccc12ebe9e9c")


SOURCE = "fda5b0a6064aeff937f91b4b37150778b70df1b7d18356a5c929b19b663e34fa"
CASES = tuple(MODULE + "::" + name for name in (
    "test_enabled_live_config_uses_import_identity_and_account_mode",
    "test_native_providers_load_only_bound_instruments[SPOT-NETTING-instruments0]",
    "test_native_providers_load_only_bound_instruments[USDT_FUTURES-HEDGING-instruments1]",
    "test_native_providers_reject_unbound_instruments[SPOT-instruments0]",
    "test_native_providers_reject_unbound_instruments[SPOT-instruments2]",
    "test_native_providers_reject_unbound_instruments[SPOT-instruments3]",
    "test_native_providers_reject_unbound_instruments[SPOT-instruments4]",
    "test_native_providers_reject_unbound_instruments[SPOT-instruments5]",
    "test_native_providers_reject_unbound_instruments[SPOT-instruments6]",
    "test_native_providers_reject_unbound_instruments[USDT_FUTURES-instruments10]",
    "test_native_providers_reject_unbound_instruments[USDT_FUTURES-instruments11]",
    "test_native_providers_reject_unbound_instruments[USDT_FUTURES-instruments12]",
    "test_native_providers_reject_unbound_instruments[USDT_FUTURES-instruments1]",
    "test_native_providers_reject_unbound_instruments[USDT_FUTURES-instruments7]",
    "test_native_providers_reject_unbound_instruments[USDT_FUTURES-instruments8]",
    "test_native_providers_reject_unbound_instruments[USDT_FUTURES-instruments9]",
    "test_strategy_snapshot_independent_native_config_copies",
))


def binding(raw):
    # Supplied by the non-privileged checkout owner before network isolation.
    fields = raw.split()
    if len(fields) not in (7, 8, 9):
        raise ValueError("missing PF2 job context")
    event, run_id, attempt, head, event_sha, checkout, tree, *parents = fields
    if (
        not re.fullmatch("[1-9][0-9]{0,19}", run_id)
        or not re.fullmatch("[1-9][0-9]{0,9}", attempt)
        or any(not re.fullmatch("[0-9a-f]{40}", x) or x == "0" * 40 for x in fields[3:])
        or event_sha != checkout
        or event not in ("push", "pull_request")
        or (event == "push" and head != checkout)
        or len(set([checkout, *parents])) != len(parents) + 1
        or (event == "pull_request" and (len(parents) != 2 or parents[1] != head))
    ):
        raise ValueError("inconsistent PF2 job context")
    return {
        "event": event, "run_id": run_id, "attempt": attempt, "head": head,
        "checkout": checkout, "tree": tree,
    }


def receipt(role, context, nodes, package):
    patterns = {
        "head": "[a-f0-9]{40}", "checkout": "[a-f0-9]{40}", "tree": "[a-f0-9]{40}",
        "event": "push|pull_request", "run_id": "[1-9][0-9]{0,19}", "attempt": "[1-9][0-9]{0,9}",
    }
    if (
        role not in ("lightweight", "native") or tuple(nodes) != CASES
        or not isinstance(context, dict) or context.keys() != patterns.keys()
        or any(not isinstance(context[k], str) or not re.fullmatch(v, context[k])
               for k, v in patterns.items())
        or (context["head"] == context["checkout"]) != (context["event"] == "push")
        or any(context[k] == "0" * 40 for k in ("head", "checkout", "tree"))
    ):
        raise ValueError("invalid PF2 receipt")
    if role == "lightweight":
        if package is not None:
            raise ValueError("unexpected native package")
    elif (
        not isinstance(package, dict)
        or package.keys() != {"version", "file_count", "record_sha256", "files_sha256"}
        or package["version"] != "1.224.0"
        or type(package["file_count"]) is not int or not 2 <= package["file_count"] <= 100000
        or any(not isinstance(package[k], str) or not re.fullmatch("[a-f0-9]{64}", package[k])
               for k in ("record_sha256", "files_sha256"))
    ):
        raise ValueError("missing PF2 package proof")
    selection = {}
    if role == "lightweight":
        selection["governance"] = {"count": GOVERNANCE[0], "ids_sha256": GOVERNANCE[1]}
    return json.dumps({
        **selection,
        **context, "role": role, "source": SOURCE, "nodes": nodes, "package": package,
        "result": "passed" if role == "native" else "skipped",
    }, sort_keys=True, separators=(",", ":"))


def verify_pair(reports, context):
    if len(reports) != 2:
        raise ValueError("missing PF2 counterpart")
    for payload, role in zip(reports, ("lightweight", "native"), strict=True):
        if not isinstance(payload, str) or len(payload) > 8192:
            raise ValueError("invalid PF2 report")
        try:
            data = json.loads(payload)
        except RecursionError:
            raise ValueError("malformed PF2 report") from None
        if not isinstance(data, dict) or payload != receipt(role, context, CASES, data.get("package")):
            raise ValueError("unmatched PF2 counterpart")


_PYO3 = "nautilus_trader.core.nautilus_pyo3"
_CHILDREN = frozenset((
    "analysis architect backtest binance bitmex bybit common core cryptography databento "
    "deribit dydx execution hyperliquid indicators infrastructure kraken live model network "
    "okx persistence polymarket sandbox serialization tardis testkit trading"
).split())


def native_identity() -> dict:
    """Verify loaded Nautilus files against the interpreter's single wheel install."""
    name, version = "nautilus_trader", "1.224.0"
    try:
        if sys.prefix == sys.base_prefix:
            raise ValueError
        (dist,) = islice(metadata.distributions(name=name), 2)
        prefix = Path(sys.prefix).resolve(strict=True)
        site = Path(dist.locate_file(""))
        roots = {Path(sysconfig.get_path(key)) for key in ("purelib", "platlib")}
        if site not in roots:
            raise ValueError
        resolved_site = site.resolve(strict=True)
        if not resolved_site.is_relative_to(prefix):
            raise ValueError

        # Bind discovery to the exact dist-info directory before reading any headers.
        info = site / f"{name}-{version}.dist-info"
        if not isinstance(dist, metadata.PathDistribution) or dist._path != info or info.is_symlink():
            raise ValueError
        headers, record = info / "METADATA", info / "RECORD"
        for path, limit in ((headers, 1 << 20), (record, 8 << 20)):
            if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
                raise ValueError
        meta = BytesHeaderParser().parsebytes(headers.read_bytes())
        names = meta.get_all("Name", [])
        if (
            meta.defects or len(names) != 1 or names[0].lower().replace("-", "_") != name
            or meta.get_all("Version") != [version]
        ):
            raise ValueError

        raw = record.read_bytes()
        entries = {}
        for relative, digest, size in csv.reader(io.StringIO(raw.decode(), newline=""), strict=True):
            if (
                not relative or relative in entries or len(entries) >= 50000
                or relative.startswith("/") or "\\" in relative
                or any(part in ("", ".", "..") for part in relative.split("/"))
            ):
                raise ValueError
            entries[relative] = digest, size

        # RECORD is an index, never a list of paths to open.
        modules = {
            key: module for key, module in sys.modules.copy().items()
            if key == name or key.startswith(name + ".")
        }
        if modules[name].__version__ != version:
            raise ValueError

        # 1.224.0 reexports the last PyO3 child's dunders on the extension.
        parent = modules.get(_PYO3)
        reexported = parent is not None and parent.__name__ == "tardis"
        if reexported:
            core = modules["nautilus_trader.core"]
            directory = site / name / "core"
            if (
                not isinstance(parent, ModuleType) or vars(core).get("nautilus_pyo3") is not parent
                or core.__file__ != str(directory / "__init__.py")
                or directory.resolve(strict=True) != resolved_site / name / "core"
                or not directory.is_dir()
                or any(vars(parent).get(attr) is not None for attr in ("__spec__", "__loader__"))
            ):
                raise ValueError
            children = {k.removeprefix(_PYO3 + ".") for k in modules if k.startswith(_PYO3 + ".")}
            if children != _CHILDREN:
                raise ValueError
            for leaf in children:
                child = modules.pop(f"{_PYO3}.{leaf}")
                if (
                    not isinstance(child, ModuleType) or child.__name__ != leaf
                    or vars(parent).get(leaf) is not child
                    or any(vars(child).get(a) is not None for a in ("__file__", "__spec__", "__loader__"))
                ):
                    raise ValueError

        verified = []
        native = False
        # Verify every package initializer before looking up its children.
        for key in sorted(modules):
            module = modules[key]
            # core/rust has __init__.pxd, not __init__.py. Its actual
            # Cython children still require ordinary extension verification.
            if key == "nautilus_trader.core.rust":
                directory_rust = site / name / "core/rust"
                spec = module.__spec__
                if (
                    not isinstance(spec.loader, NamespaceLoader) or spec.loader is not module.__loader__
                    or spec.name != key or module.__name__ != key or spec.origin is not None
                    or getattr(module, "__file__", None) is not None
                    or spec.submodule_search_locations is not module.__path__
                    or list(module.__path__) != [str(directory_rust)]
                    or directory_rust.resolve(strict=True) != resolved_site / name / "core/rust"
                    or not directory_rust.is_dir()
                    or {k for k in modules if k.startswith(key + ".")} != {key + ".common", key + ".model"}
                ):
                    raise ValueError
                continue
            if reexported and key == _PYO3:
                spec = PathFinder.find_spec(key, [str(directory)])
                if spec is None or not isinstance(spec.loader, ExtensionFileLoader):
                    raise ValueError
            else:
                spec = module.__spec__
                if spec.loader is not module.__loader__:
                    raise ValueError
            path = Path(module.__file__)
            if key.startswith("nautilus_trader.core.rust.") and not isinstance(spec.loader, ExtensionFileLoader):
                raise ValueError
            stem = key.replace(".", "/")
            relative = path.relative_to(site).as_posix()
            if (
                spec.name != key or spec.origin != module.__file__
                or spec.loader.path != spec.origin or spec.loader.name != key
            ):
                raise ValueError
            if relative == stem + "/__init__.py":
                if (
                    module.__path__ != [str(path.parent)]
                    or spec.submodule_search_locations != module.__path__
                ):
                    raise ValueError
            elif key == name:
                raise ValueError
            elif relative != stem + ".py":
                if not isinstance(spec.loader, ExtensionFileLoader) or not any(
                    relative == stem + suffix for suffix in EXTENSION_SUFFIXES
                ):
                    raise ValueError
                native = True

            expected, size = entries[relative]
            if path.resolve(strict=True) != resolved_site / relative or not path.is_file():
                raise ValueError
            length = path.stat().st_size
            if size != str(length) or length > 1 << 30:
                raise ValueError
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256")
            encoded = urlsafe_b64encode(digest.digest()).decode().rstrip("=")
            if expected != "sha256=" + encoded:
                raise ValueError
            verified.append((relative, length, digest.hexdigest()))
        if not native:
            raise ValueError
        normalized = json.dumps(sorted(verified), separators=(",", ":")).encode()
        return {
            "version": version,
            "file_count": len(verified),
            "record_sha256": hashlib.sha256(raw).hexdigest(),
            "files_sha256": hashlib.sha256(normalized).hexdigest(),
        }
    except (AttributeError, ImportError, KeyError, OSError, RuntimeError, TypeError, ValueError, csv.Error):
        raise ValueError("invalid native identity") from None


def absent():
    return "nautilus_trader" not in sys.modules and find_spec("nautilus_trader") is None


def reviewed_arguments(tree, families):
    # Only the pinned PF2 decorators: literal strings or tuples of strings.
    # Never use callspec.params as the source of truth for the actual call.
    result = {}
    for function in tree.body:
        if not isinstance(function, ast.FunctionDef):
            continue
        family = MODULE + "::" + function.name
        if family not in families:
            continue
        if not function.args.args:
            result[family] = {}
            continue
        (mark,) = (d for d in function.decorator_list if isinstance(d, ast.Call)
                   and ast.unparse(d.func) == "pytest.mark.parametrize")
        names = ast.literal_eval(mark.args[0]).split(",")
        for index, values in enumerate(ast.literal_eval(mark.args[1])):
            row = dict(zip(names, [values] if len(names) == 1 else values, strict=True))
            label = "-".join(
                value if isinstance(value, str) else f"{name}{index}"
                for name, value in row.items()
            )
            result[f"{family}[{label}]"] = row
    return result


def literal(value):
    return type(value) is str or (
        type(value) is tuple and all(type(part) is str for part in value)
    )


class Observer:
    def __init__(self, role, wanted, raw):
        self.raw = raw
        self.role = role
        self.lightweight = role == "lightweight"
        self.wanted = Counter(wanted)
        self.validated = None if self.lightweight else self.wanted.copy()
        self.scheduled = False
        self.families = {node.partition("[")[0] for node in wanted}
        self.collected = Counter()
        self.started = Counter()
        self.bodies = Counter()
        self.phases = {"setup": Counter(), "call": Counter(), "teardown": Counter()}
        self.created = {phase: Counter() for phase in self.phases}
        self.failed = False
        self.finished = False
        self.active = None

    def pytest_make_parametrize_id(self, val, argname):
        # Long automatic IDs vary across pytest versions. Bind the input,
        # not its position, without changing any explicit or native IDs.
        if not self.lightweight or type(val) not in (bytes, str) or len(val) <= 100:
            return None
        raw = val if isinstance(val, bytes) else val.encode("utf-8")
        return f"{argname}-{type(val).__name__}-{hashlib.sha256(raw).hexdigest()}"

    def pytest_configure(self, config):
        # Compare actual code objects, including pytest's assertion rewriting,
        # to a fresh compile of the pinned bytes. Never execute the copy.
        filename = str(Path(MODULE).absolute())
        tree = ast.parse(self.raw, filename=filename)
        self.arguments = reviewed_arguments(tree, self.families)
        if self.arguments.keys() != self.wanted.keys():
            self.failed = True
        if config.getoption("assertmode") == "rewrite":
            rewrite_asserts(tree, self.raw, filename, config)
        module = compile(tree, filename, "exec", dont_inherit=True)
        self.expected = {
            code.co_name: code for code in module.co_consts if isinstance(code, CodeType)
        }

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_itemcollected(self, item):
        node = item.nodeid
        if node.partition("[")[0] in self.families and node not in self.wanted:
            self.failed = True
        if self.lightweight or node in self.wanted:
            self.collected[node] += 1
        if node in self.wanted:
            original = item.obj
            name = node.partition("[")[0].split("::")[-1]
            expected = self.expected.get(name)

            def matches():
                return (
                    isinstance(original, FunctionType)
                    and original.__globals__ is vars(item.module)
                    and original.__code__.co_filename == str(Path(MODULE).absolute())
                    and original.__code__ == expected
                )

            if not matches():
                self.failed = True
                return (yield)

            @wraps(original)
            def observed(*args, **kwargs):
                self.started[node] += 1
                if (
                    self.active is not item or item.nodeid != node
                    or args or not all(map(literal, kwargs.values()))
                    or kwargs != self.arguments.get(node)
                ):
                    self.failed = True
                    raise ValueError("unexpected PF2 arguments")
                if not matches() or (self.role == "lightweight" and not absent()):
                    self.failed = True
                    raise ValueError("unexpected PF2 body or installation")
                try:
                    result = original(*args, **kwargs)
                except pytest.skip.Exception as exc:
                    # Distinguish importorskip("nautilus_trader") from a
                    # different missing dependency or an unrelated skip.
                    trace = exc.__traceback__
                    while trace.tb_next:
                        trace = trace.tb_next
                    frame = trace.tb_frame
                    if (
                        self.role == "lightweight"
                        and frame.f_code is pytest.importorskip.__code__
                        and frame.f_locals.get("modname") == "nautilus_trader"
                        and absent()
                    ):
                        self.bodies[node] += 1
                    raise
                if self.role == "native" and result is None:
                    self.bodies[node] += 1
                return result

            item.obj = observed
        elif self.lightweight:
            original = item.obj

            @wraps(original)
            def direct(*args, **kwargs):
                if self.active is not item or item.nodeid != node:
                    self.failed = True
                    raise ValueError("unexpected governance item")
                self.started[node] += 1
                result = original(*args, **kwargs)
                if result is None:
                    self.bodies[node] += 1
                return result

            item.obj = direct
        return (yield)

    def pytest_collection_finish(self, session):
        if not self.lightweight:
            return
        selected = Counter(item.nodeid for item in session.items)
        digest = hashlib.sha256()
        ordered = sorted(selected)
        for node in ordered:
            digest.update((node + "\n").encode("utf-8"))
        findings = (
            self.failed, self.validated is not None,
            selected != self.collected, not self.wanted <= selected,
            any(n != 1 for n in selected.values()),
            len(selected) != GOVERNANCE[0], digest.hexdigest() != GOVERNANCE[1],
        )
        if any(findings):
            self.failed = True
            # Failure diagnostics only. Short tags locate drift, never authorize it.
            print("NTV4_DRIFT counts", self.collected.total(), selected.total(), len(selected),
                  *map(int, findings), digest.hexdigest(), file=sys.stderr)
            for start in range(0, min(len(ordered), 8192), 128):
                tags = "".join(hashlib.sha256(n.encode()).hexdigest()[:12]
                               for n in ordered[start:start + 128])
                print("NTV4_DRIFT ids", start, tags, file=sys.stderr)
            pytest.exit("unexpected governance inventory", returncode=1)
        self.validated = selected

    def pytest_deselected(self, items):
        if (self.lightweight and items) or any(item.nodeid.startswith(MODULE + "::") for item in items):
            self.failed = True

    def pytest_collectreport(self, report):
        if (self.lightweight or report.nodeid == MODULE) and not report.passed:
            self.failed = True

    def pytest_keyboard_interrupt(self, excinfo):
        # An explicit pytest.exit can return zero after all PF2 calls.
        self.failed = True

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_protocol(self, item):
        if self.lightweight and not self.scheduled:
            if self.validated is None or self.validated != Counter(t.nodeid for t in item.session.items):
                self.failed = True
                pytest.exit("unverified governance schedule", returncode=1)
            self.scheduled = True
        if self.active is not None:
            self.failed = True
        node = item.nodeid
        self.active = item
        try:
            return (yield)
        finally:
            if item.nodeid != node:
                self.failed = True
            self.active = None

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_makereport(self, item, call):
        # Phase exceptions precede any rewriting of the final report.
        if self.lightweight or item.nodeid in self.wanted:
            if self.active is not item or call.when not in self.created:
                self.failed = True
            else:
                self.created[call.when][item.nodeid] += 1
        if (self.lightweight or item.nodeid.startswith(MODULE + "::")) and call.excinfo is not None:
            if not (
                self.lightweight and item.nodeid in self.wanted and call.when == "call"
                and isinstance(call.excinfo.value, pytest.skip.Exception)
                and self.bodies[item.nodeid] == 1
            ):
                self.failed = True
        report = yield
        if report.nodeid != item.nodeid or report.when != call.when:
            self.failed = True
        return report

    def pytest_runtest_logreport(self, report):
        if not self.lightweight and not report.nodeid.startswith(MODULE + "::"):
            return
        if self.active is None or self.active.nodeid != report.nodeid:
            self.failed = True
        required = report.nodeid in self.wanted
        skip = required and self.role == "lightweight" and report.when == "call"
        if hasattr(report, "wasxfail") or not (report.skipped if skip else report.passed):
            self.failed = True
        if required or self.lightweight:
            self.phases[report.when][report.nodeid] += 1

    def pytest_sessionfinish(self, exitstatus):
        self.finished = exitstatus == 0

    def check(self):
        counts = (self.collected, self.started, self.bodies, *self.created.values(), *self.phases.values())
        if (
            self.failed or not self.finished or self.validated is None
            or any(c != self.validated for c in counts)
        ):
            raise ValueError("missing PF2 evidence")
        return sorted(self.bodies.keys() & self.wanted.keys())


def observe(role, source, wanted, args):
    path = Path(MODULE)
    raw = path.read_bytes()
    if (
        role not in ("lightweight", "native") or not wanted or len(wanted) != len(set(wanted))
        or path.resolve() != path.absolute()
        or hashlib.sha256(raw).hexdigest() != source
    ):
        raise ValueError("unexpected PF2 inputs")
    observer = Observer(role, wanted, raw)
    if pytest.main(args, plugins=[observer]) != 0:
        raise ValueError("PF2 pytest failed")
    return observer.check()


def child():
    _, role, descriptor, raw, *args = sys.argv
    sys.argv = [sys.argv[0], *args]
    result = None

    @atexit.register
    def finish():
        if result is not None:
            os.write(int(descriptor), result)

    if role == "native":
        sys.modules["strategies"] = None
        __import__("nautilus_trader")
    elif not absent():
        raise ValueError("unexpected native package on lightweight target")
    nodes = observe(role, SOURCE, CASES, args)
    package = native_identity() if role == "native" else None
    result = receipt(role, binding(raw), nodes, package).encode("ascii")


def main():
    # Keep evidence off stdout until the interpreter has shut down cleanly.
    try:
        script, role, *args = sys.argv
        if role == "--verify-pair" and not args:
            # Trusted event context comes separately, never from the reports.
            # Accept only the two complete, pre-extracted machine lines.
            context = binding(os.environ["NTV4_PF2_JOB"])
            records = []
            for _ in range(2):
                line = sys.stdin.buffer.readline(8203)
                if not line.startswith(b"NTV4_PF2 ") or not line.endswith(b"\n"):
                    raise ValueError("invalid PF2 frame")
                records.append(line[9:-1].decode("ascii"))
            if sys.stdin.buffer.read(1):
                raise ValueError("extra PF2 evidence")
            verify_pair(records, context)
            print(f"PF2 paired {len(CASES)} lightweight skips with {len(CASES)} native passes")
            return 0
        if role not in ("lightweight", "native") or args.count(MODULE) != 1:
            raise ValueError("invalid PF2 target")
        env = os.environ.copy()
        raw = env.pop("NTV4_PF2_JOB")
        context = binding(raw)
        with TemporaryFile() as output:
            fd = output.fileno()
            cmd = "import runpy,sys; sys.argv.pop(0); runpy.run_path(sys.argv[0])['child']()"
            status = subprocess.run(
                [sys.executable, "-B", "-c", cmd, script, role, str(fd), raw, *args],
                pass_fds=(fd,), stdin=subprocess.DEVNULL, env=env,
            )
            output.seek(0)
            data = output.read(8193)
        if status.returncode or len(data) > 8192:
            raise ValueError("PF2 execution failure")
        payload = data.decode("ascii")
        report = json.loads(payload)
        if (
            not isinstance(report, dict)
            or payload != receipt(role, context, CASES, report.get("package"))
        ):
            raise ValueError("unmatched PF2 evidence")
        print("NTV4_PF2 " + payload, flush=True)
        return 0
    except (KeyError, OSError, RecursionError, ValueError):
        return "PF2: missing or invalid native counterpart evidence"


if __name__ == "__main__":
    sys.exit(main())
