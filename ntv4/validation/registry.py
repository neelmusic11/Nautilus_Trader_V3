"""Explicit, reviewed factory registries with source-lock enforcement."""

from __future__ import annotations

import builtins
import copy
import re
import sys
import sysconfig
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from dis import get_instructions
from enum import Enum
from pathlib import Path
from types import (
    BuiltinFunctionType,
    CellType,
    ClassMethodDescriptorType,
    CodeType,
    FunctionType,
    GetSetDescriptorType,
    MappingProxyType,
    MemberDescriptorType,
    MethodType,
    MethodDescriptorType,
    ModuleType,
    WrapperDescriptorType,
)
from typing import Generic, Protocol, TypeVar

from .canonical import require_sha256


T = TypeVar("T")
T_co = TypeVar("T_co", covariant=True)

_REGISTRY_ID_RE = re.compile(r"^[a-z][a-z0-9_-]*/v[1-9][0-9]*$")
_SOURCE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
_IMMUTABLE_STATE_ATOM_TYPES = frozenset(
    {
        type(None),
        bool,
        bytes,
        ClassMethodDescriptorType,
        complex,
        float,
        GetSetDescriptorType,
        int,
        MemberDescriptorType,
        MethodDescriptorType,
        range,
        re.Pattern,
        str,
        type(sys.version_info),
        type(Ellipsis),
        type(NotImplemented),
        WrapperDescriptorType,
    }
)
_SAFE_NATIVE_STATE_BASE_TYPES = frozenset(
    {bytearray, dict, frozenset, list, object, set, tuple}
)
_NATIVE_BEHAVIOR_MEMBER_TYPES = frozenset(
    {
        BuiltinFunctionType,
        ClassMethodDescriptorType,
        GetSetDescriptorType,
        MethodDescriptorType,
        WrapperDescriptorType,
    }
)
_PLATFORM_SOURCE_ROOT = Path(__file__).resolve().parents[1]
_STDLIB_SOURCE_ROOT = Path(sysconfig.get_path("stdlib")).resolve()
_UNSAFE_DYNAMIC_BUILTINS = frozenset(
    {
        builtins.__import__,
        builtins.compile,
        builtins.delattr,
        builtins.dir,
        builtins.eval,
        builtins.exec,
        builtins.getattr,
        builtins.globals,
        builtins.hasattr,
        builtins.locals,
        builtins.setattr,
        builtins.vars,
    }
)
_UNSAFE_IMPORT_OPNAMES = frozenset({"IMPORT_FROM", "IMPORT_NAME", "IMPORT_STAR"})


@dataclass(frozen=True)
class _RuntimeCodeMember:
    path: str
    descriptor: object
    function: FunctionType
    code: CodeType


@dataclass(frozen=True)
class _RuntimeFunctionLock:
    function: FunctionType
    code: CodeType
    defaults: tuple[object, ...] | None = None
    kwdefaults: dict[str, object] | None = None
    kwdefault_items: tuple[tuple[str, object], ...] = ()
    tracks_defaults: bool = False


@dataclass(frozen=True)
class _RuntimeTypeLock:
    value: type
    mro_snapshot: tuple[type, ...]
    code_members: tuple[_RuntimeCodeMember, ...]
    namespace_members: tuple[tuple[str, object], ...]


@dataclass(frozen=True)
class _RuntimeGlobalLock:
    namespace: dict[str, object]
    name: str
    value: object


@dataclass(frozen=True)
class _RuntimeAttributeLock:
    owner: object
    name: str
    value: object


@dataclass(frozen=True)
class _RuntimeClassAttributeLock:
    lookup_owner: type
    defining_owner: type
    name: str
    descriptor: object


@dataclass(frozen=True)
class _RuntimeCellLock:
    cell: CellType
    value: object


@dataclass(frozen=True)
class _RuntimeStateLock:
    value: object
    snapshot: object


@dataclass(frozen=True)
class _StrictFactoryRuntimeLock:
    call_owner: type
    call_descriptor: FunctionType
    functions: tuple[_RuntimeFunctionLock, ...]
    types: tuple[_RuntimeTypeLock, ...]
    globals: tuple[_RuntimeGlobalLock, ...]
    attributes: tuple[_RuntimeAttributeLock, ...]
    class_attributes: tuple[_RuntimeClassAttributeLock, ...]
    cells: tuple[_RuntimeCellLock, ...]
    states: tuple[_RuntimeStateLock, ...]


def _deeply_immutable(value: object, visited: set[int] | None = None) -> bool:
    if type(value) in _IMMUTABLE_STATE_ATOM_TYPES:
        return True
    if visited is None:
        visited = set()
    value_id = id(value)
    if value_id in visited:
        return True
    visited.add(value_id)
    if isinstance(value, Enum):
        try:
            state = object.__getattribute__(value, "__dict__")
        except (AttributeError, TypeError):
            return False
        if type(state) is not dict or not set(state).issubset(
            {"__objclass__", "_name_", "_sort_order_", "_value_"}
        ):
            return False
        return _deeply_immutable(value.value, visited)
    if type(value) not in (tuple, frozenset):
        return False
    return all(_deeply_immutable(item, visited) for item in value)


def _supports_complete_runtime_state(value_type: type) -> bool:
    """Reject native extension state which Python structure cannot enumerate."""

    for owner in value_type.__mro__:
        if owner in _SAFE_NATIVE_STATE_BASE_TYPES:
            continue
        if any(
            name not in {"__dict__", "__weakref__"}
            and type(descriptor) in _NATIVE_BEHAVIOR_MEMBER_TYPES
            for name, descriptor in owner.__dict__.items()
        ):
            return False
    return True


def _runtime_class_attribute(
    lookup_owner: type,
    name: str,
) -> tuple[type, object] | None:
    """Resolve a class attribute's defining dictionary without invoking it."""

    metaclass_candidates = tuple(
        (owner, owner.__dict__[name])
        for owner in type(lookup_owner).__mro__
        if name in owner.__dict__
    )
    for defining_owner, descriptor in metaclass_candidates:
        descriptor_type = type(descriptor)
        if any(
            "__set__" in owner.__dict__ or "__delete__" in owner.__dict__
            for owner in descriptor_type.__mro__
        ):
            return defining_owner, descriptor
    for defining_owner in lookup_owner.__mro__:
        if name in defining_owner.__dict__:
            return defining_owner, defining_owner.__dict__[name]
    return metaclass_candidates[0] if metaclass_candidates else None


def _declared_slot_descriptors(
    value_type: type,
) -> tuple[tuple[type, str, MemberDescriptorType], ...]:
    """Return every Python slot descriptor, including name-mangled slots."""

    descriptors: list[tuple[type, str, MemberDescriptorType]] = []
    for owner in value_type.__mro__:
        slots = owner.__dict__.get("__slots__", ())
        if type(slots) is str:
            slots = (slots,)
        if type(slots) not in (tuple, list):
            raise TypeError("unsupported runtime state")
        for declared_name in slots:
            if type(declared_name) is not str:
                raise TypeError("unsupported runtime state")
            if declared_name in {"__dict__", "__weakref__"}:
                continue
            storage_name = declared_name
            if declared_name.startswith("__") and not declared_name.endswith("__"):
                owner_name = owner.__name__.lstrip("_")
                if owner_name:
                    storage_name = f"_{owner_name}{declared_name}"
            descriptor = owner.__dict__.get(storage_name)
            if type(descriptor) is not MemberDescriptorType:
                raise TypeError("unsupported runtime state")
            descriptors.append((owner, storage_name, descriptor))
    return tuple(descriptors)


def _snapshot_runtime_state(
    value: object,
    *,
    bind_identity: bool = True,
) -> object:
    """Capture supported Python state without invoking user equality methods."""

    memo: dict[int, int] = {}
    nodes: list[object] = []

    def atom(current: object) -> object | None:
        current_type = type(current)
        if current_type in {type(None), bool, bytes, int, str}:
            return ("value", current_type, current)
        if current_type is type(sys.version_info):
            return ("version_info", tuple(current))
        if current_type is float:
            return ("float", current.hex())
        if current_type is complex:
            return ("complex", current.real.hex(), current.imag.hex())
        if current_type is range:
            return ("range", current.start, current.stop, current.step)
        if current_type is re.Pattern:
            return ("pattern", current.pattern, current.flags)
        if current is Ellipsis:
            return ("ellipsis",)
        if current is NotImplemented:
            return ("not_implemented",)
        if current_type in {
            ClassMethodDescriptorType,
            GetSetDescriptorType,
            MemberDescriptorType,
            MethodDescriptorType,
            WrapperDescriptorType,
        }:
            return ("identity", current_type, id(current))
        if isinstance(current, Enum):
            if not _deeply_immutable(current):
                raise TypeError("unsupported runtime state")
            return ("enum", current_type, current.name)
        return None

    def instance_state(current: object) -> tuple[object, tuple[object, ...]]:
        try:
            raw_dict = object.__getattribute__(current, "__dict__")
        except (AttributeError, TypeError):
            raw_dict = None
        if raw_dict is not None and type(raw_dict) is not dict:
            raise TypeError("unsupported runtime state")
        dict_state = freeze(raw_dict) if raw_dict is not None else None

        slot_state: list[object] = []
        for owner, storage_name, descriptor in _declared_slot_descriptors(
            type(current)
        ):
            try:
                slot_value = descriptor.__get__(current, type(current))
            except AttributeError:
                slot_state.append((owner, storage_name, "missing"))
            except TypeError as exc:
                raise TypeError("unsupported runtime state") from exc
            else:
                slot_state.append((owner, storage_name, "value", freeze(slot_value)))
        return dict_state, tuple(slot_state)

    def freeze(current: object) -> object:
        atom_value = atom(current)
        if atom_value is not None:
            return atom_value
        if isinstance(
            current,
            (BuiltinFunctionType, FunctionType, ModuleType, type),
        ):
            raise TypeError("unsupported runtime state")
        if not _supports_complete_runtime_state(type(current)):
            raise TypeError("unsupported runtime state")

        current_id = id(current)
        existing = memo.get(current_id)
        if existing is not None:
            return ("ref", existing)
        node_index = len(nodes)
        memo[current_id] = node_index
        nodes.append(None)

        current_type = type(current)
        if isinstance(current, dict):
            payload = tuple(
                (freeze(key), freeze(item)) for key, item in dict.items(current)
            )
            extra = instance_state(current) if current_type is not dict else None
            node = ("dict", current_type, payload, extra)
        elif isinstance(current, list):
            payload = tuple(freeze(item) for item in list.__iter__(current))
            extra = instance_state(current) if current_type is not list else None
            node = ("list", current_type, payload, extra)
        elif isinstance(current, tuple):
            payload = tuple(freeze(item) for item in tuple.__iter__(current))
            extra = instance_state(current) if current_type is not tuple else None
            node = ("tuple", current_type, payload, extra)
        elif isinstance(current, set):
            payload = tuple(freeze(item) for item in set.__iter__(current))
            extra = instance_state(current) if current_type is not set else None
            node = ("set", current_type, payload, extra)
        elif isinstance(current, frozenset):
            payload = tuple(freeze(item) for item in frozenset.__iter__(current))
            extra = instance_state(current) if current_type is not frozenset else None
            node = ("frozenset", current_type, payload, extra)
        elif isinstance(current, bytearray):
            extra = instance_state(current) if current_type is not bytearray else None
            node = ("bytearray", current_type, bytes(current), extra)
        else:
            object_state = instance_state(current)
            if object_state == (None, ()):
                node = (
                    ("identity_object", current_type, current_id)
                    if bind_identity
                    else ("stateless_object", current_type)
                )
            else:
                node = ("object", current_type, object_state)
        nodes[node_index] = node
        return ("ref", node_index)

    root = freeze(value)
    return (root, tuple(nodes))


def _runtime_code_members(value: type) -> tuple[_RuntimeCodeMember, ...]:
    members: list[_RuntimeCodeMember] = []
    for name, descriptor in sorted(value.__dict__.items()):
        functions: tuple[tuple[str, FunctionType], ...]
        if type(descriptor) is FunctionType:
            functions = ((name, descriptor),)
        elif (
            type(descriptor) in (classmethod, staticmethod)
            and type(descriptor.__func__) is FunctionType
        ):
            functions = ((name, descriptor.__func__),)
        elif type(descriptor) is property:
            functions = tuple(
                (f"{name}.{role}", function)
                for role, function in (
                    ("get", descriptor.fget),
                    ("set", descriptor.fset),
                    ("delete", descriptor.fdel),
                )
                if type(function) is FunctionType
            )
        else:
            functions = ()
        members.extend(
            _RuntimeCodeMember(
                path=path,
                descriptor=descriptor,
                function=function,
                code=function.__code__,
            )
            for path, function in functions
        )
    return tuple(members)


def _runtime_type_namespace_members(
    value: type,
) -> tuple[tuple[str, object], ...]:
    """Snapshot exact class bindings without invoking descriptor behavior."""

    return tuple(sorted(value.__dict__.items()))


def _is_platform_source_function(function: FunctionType) -> bool:
    module_name = function.__module__
    if type(module_name) is not str:
        return False
    module = sys.modules.get(module_name)
    if module is None or function.__globals__ is not vars(module):
        return False
    module_filename = getattr(module, "__file__", None)
    code_filename = function.__code__.co_filename
    if type(module_filename) is not str or code_filename.startswith("<"):
        return False
    try:
        module_path = Path(module_filename).resolve()
        code_path = Path(code_filename).resolve()
        module_path.relative_to(_PLATFORM_SOURCE_ROOT)
        code_path.relative_to(_PLATFORM_SOURCE_ROOT)
    except (OSError, ValueError):
        return False
    return module_path == code_path


def _is_stdlib_source_function(function: FunctionType) -> bool:
    module_name = function.__module__
    if type(module_name) is not str:
        return False
    module = sys.modules.get(module_name)
    if module is None or function.__globals__ is not vars(module):
        return False
    filename = function.__code__.co_filename
    if filename.startswith("<frozen "):
        return module_name in sys.stdlib_module_names
    module_filename = getattr(module, "__file__", None)
    if type(module_filename) is not str or filename.startswith("<"):
        return False
    try:
        module_path = Path(module_filename).resolve()
        code_path = Path(filename).resolve()
        relative = code_path.relative_to(_STDLIB_SOURCE_ROOT)
        module_path.relative_to(_STDLIB_SOURCE_ROOT)
    except (OSError, ValueError):
        return False
    return module_path == code_path and not any(
        part in {"dist-packages", "site-packages"} for part in relative.parts
    )


def _capture_strict_factory_runtime_lock(
    factory: object,
) -> _StrictFactoryRuntimeLock:
    call_owner = next(
        (owner for owner in type(factory).__mro__ if "__call__" in owner.__dict__),
        None,
    )
    if call_owner is None:
        raise TypeError("factory must support safe registry snapshotting")
    call_descriptor = call_owner.__dict__["__call__"]
    if type(call_descriptor) is not FunctionType:
        raise TypeError("factory must support safe registry snapshotting")

    function_locks: list[_RuntimeFunctionLock] = []
    type_locks: list[_RuntimeTypeLock] = []
    global_locks: list[_RuntimeGlobalLock] = []
    attribute_locks: list[_RuntimeAttributeLock] = []
    class_attribute_locks: list[_RuntimeClassAttributeLock] = []
    cell_locks: list[_RuntimeCellLock] = []
    state_locks: list[_RuntimeStateLock] = []
    visited_function_owners: set[tuple[int, int | None, bool]] = set()
    locked_types: set[int] = set()

    def reject_mutable_state(context: str = "") -> None:
        detail = f" ({context})" if context else ""
        raise TypeError(
            "factory must support safe registry snapshotting: "
            f"strict factory call graph uses mutable global state{detail}"
        )

    def used_only_for_identity_comparison(
        instructions: tuple[object, ...],
        value_index: int,
    ) -> bool:
        """Recognize ``module is other_module`` without resolving module state."""

        for following in instructions[value_index + 1 : value_index + 3]:
            if following.opname == "IS_OP":
                return True
            if not following.opname.startswith("LOAD_"):
                return False
        return False

    def capture_type_behavior(
        value_type: type,
        *,
        inspect_all_members: bool = False,
        inspect_construction: bool = True,
    ) -> None:
        class_owners = value_type.__mro__
        metaclass_owners = type(value_type).__mro__
        behavior_owners = (*class_owners, *metaclass_owners)
        for behavior_owner in behavior_owners:
            owner_id = id(behavior_owner)
            if owner_id in locked_types:
                continue
            locked_types.add(owner_id)
            code_members = _runtime_code_members(behavior_owner)
            type_locks.append(
                _RuntimeTypeLock(
                    value=behavior_owner,
                    mro_snapshot=behavior_owner.__mro__,
                    code_members=code_members,
                    namespace_members=_runtime_type_namespace_members(behavior_owner),
                )
            )

        if inspect_all_members:
            members_to_inspect = tuple(
                (value_type, member, True)
                for owner in class_owners
                for member in _runtime_code_members(owner)
            )
        elif inspect_construction:
            members_to_inspect = tuple(
                (value_type, member, True)
                for owner in class_owners
                for member in _runtime_code_members(owner)
                if member.path.split(".", maxsplit=1)[0] in {"__init__", "__new__"}
            )
        else:
            members_to_inspect = ()
        if inspect_all_members or inspect_construction:
            members_to_inspect += tuple(
                (value_type, member, True)
                for owner in metaclass_owners
                for member in _runtime_code_members(owner)
                if member.path.split(".", maxsplit=1)[0] == "__call__"
            )
        for owner, member, inspect_external in members_to_inspect:
            try:
                capture_function(
                    member.function,
                    owner=owner,
                    inspect_external=inspect_external,
                )
            except TypeError as exc:
                raise TypeError(
                    f"{exc} (while binding type "
                    f"{value_type.__module__}.{value_type.__qualname__})"
                ) from exc

    def capture_value(
        value: object,
        *,
        allow_mutable_state: bool = False,
        inspect_type_all_members: bool = False,
        inspect_type_construction: bool = True,
        context: str = "",
    ) -> None:
        if _deeply_immutable(value):
            return
        if type(value) is BuiltinFunctionType:
            if value in _UNSAFE_DYNAMIC_BUILTINS:
                reject_mutable_state(context)
            bound_owner = getattr(value, "__self__", None)
            if bound_owner is not None and type(bound_owner) is not ModuleType:
                capture_value(
                    bound_owner,
                    allow_mutable_state=allow_mutable_state,
                    inspect_type_all_members=inspect_type_all_members,
                    inspect_type_construction=inspect_type_construction,
                    context=context,
                )
            return
        if type(value) is FunctionType:
            capture_function(value, owner=None, inspect_external=True)
            return
        if type(value) is MethodType:
            bound_owner = value.__self__
            capture_value(
                bound_owner,
                allow_mutable_state=allow_mutable_state,
                inspect_type_all_members=inspect_type_all_members,
            )
            capture_function(
                value.__func__,
                owner=bound_owner
                if isinstance(bound_owner, type)
                else type(bound_owner),
                inspect_external=True,
            )
            return
        if type(value) is ModuleType:
            reject_mutable_state(context)
        if isinstance(value, type):
            capture_type_behavior(
                value,
                inspect_all_members=inspect_type_all_members,
                inspect_construction=inspect_type_construction,
            )
            return
        if allow_mutable_state:
            try:
                snapshot = _snapshot_runtime_state(value)
            except (AttributeError, TypeError, ValueError):
                reject_mutable_state(context)
            state_locks.append(_RuntimeStateLock(value=value, snapshot=snapshot))
            capture_type_behavior(type(value), inspect_all_members=True)
            return
        reject_mutable_state(context)

    def capture_class_attribute(
        owner: type,
        name: str,
        *,
        allow_mutable_state: bool = False,
        inspect_type_all_members: bool = False,
        context: str = "",
    ) -> None:
        resolved = _runtime_class_attribute(owner, name)
        if resolved is None:
            return
        defining_owner, descriptor = resolved
        class_attribute_locks.append(
            _RuntimeClassAttributeLock(
                lookup_owner=owner,
                defining_owner=defining_owner,
                name=name,
                descriptor=descriptor,
            )
        )
        if type(descriptor) is ModuleType:
            return
        if type(descriptor) is FunctionType:
            capture_function(
                descriptor,
                owner=owner,
                inspect_external=True,
            )
        elif (
            type(descriptor) in (classmethod, staticmethod)
            and type(descriptor.__func__) is FunctionType
        ):
            capture_function(
                descriptor.__func__,
                owner=(owner if type(descriptor) is classmethod else None),
                inspect_external=True,
            )
        elif type(descriptor) is property:
            for function in (descriptor.fget, descriptor.fset, descriptor.fdel):
                if type(function) is FunctionType:
                    capture_function(
                        function,
                        owner=owner,
                        inspect_external=True,
                    )
        else:
            capture_value(
                descriptor,
                allow_mutable_state=allow_mutable_state,
                inspect_type_all_members=inspect_type_all_members,
                context=context,
            )

    def capture_attribute_path(
        initial_value: object,
        instructions: tuple[object, ...],
        start_index: int,
        *,
        allow_mutable_state: bool,
        inspect_type_all_members: bool,
        context: str,
    ) -> bool:
        owner = initial_value
        index = start_index + 1
        found_attribute = False
        terminal_native_bound_method = False
        while index < len(instructions):
            instruction = instructions[index]
            if instruction.opname not in {"LOAD_ATTR", "LOAD_METHOD"}:
                break
            name = instruction.argval
            if type(name) is not str:
                raise TypeError("factory must support safe registry snapshotting")
            lookup_owner = owner if isinstance(owner, type) else type(owner)
            resolved = _runtime_class_attribute(lookup_owner, name)
            capture_class_attribute(
                lookup_owner,
                name,
                allow_mutable_state=allow_mutable_state,
                inspect_type_all_members=inspect_type_all_members,
                context=context,
            )
            capture_class_attribute(
                type(owner),
                "__getattribute__",
                allow_mutable_state=allow_mutable_state,
                inspect_type_all_members=inspect_type_all_members,
                context=context,
            )
            try:
                value = getattr(owner, name)
            except (AttributeError, TypeError) as exc:
                raise TypeError(
                    "factory must support safe registry snapshotting"
                ) from exc
            if type(owner) in {FunctionType, ModuleType}:
                attribute_locks.append(
                    _RuntimeAttributeLock(owner=owner, name=name, value=value)
                )
            descriptor = None if resolved is None else resolved[1]
            terminal_native_bound_method = (
                type(descriptor) is MethodDescriptorType
                and getattr(value, "__self__", None) is owner
            )
            owner = value
            found_attribute = True
            index += 1
        if not found_attribute:
            return False
        if type(owner) is ModuleType:
            if index >= len(instructions) or instructions[index].opname != "IS_OP":
                reject_mutable_state()
            return True
        if terminal_native_bound_method:
            return True
        try:
            capture_value(
                owner,
                allow_mutable_state=allow_mutable_state,
                inspect_type_all_members=inspect_type_all_members,
            )
        except TypeError as exc:
            if "mutable global state" in str(exc):
                reject_mutable_state(
                    f"{context} resolves an attribute path to "
                    f"{type(owner).__module__}.{type(owner).__qualname__}"
                )
            raise
        return True

    def capture_function(
        function: FunctionType,
        *,
        owner: type | None,
        inspect_external: bool = False,
    ) -> None:
        platform_source = _is_platform_source_function(function)
        stdlib_source = _is_stdlib_source_function(function)
        inspect_body = platform_source or inspect_external
        allow_mutable_state = stdlib_source
        inspect_type_all_members = not platform_source and not stdlib_source
        visit_key = (
            id(function),
            None if owner is None else id(owner),
            inspect_body,
        )
        if visit_key in visited_function_owners:
            return
        visited_function_owners.add(visit_key)
        if not inspect_body:
            function_locks.append(
                _RuntimeFunctionLock(function=function, code=function.__code__)
            )
            return
        defaults = function.__defaults__
        if defaults is not None:
            if platform_source:
                if not _deeply_immutable(defaults):
                    reject_mutable_state()
            elif type(defaults) is tuple:
                for value in defaults:
                    capture_value(
                        value,
                        inspect_type_all_members=inspect_type_all_members,
                    )
            else:
                reject_mutable_state()
        kwdefaults = function.__kwdefaults__
        if kwdefaults is None:
            kwdefault_items: tuple[tuple[str, object], ...] = ()
        elif type(kwdefaults) is dict and all(type(name) is str for name in kwdefaults):
            if platform_source and not all(
                _deeply_immutable(value) for value in kwdefaults.values()
            ):
                reject_mutable_state()
            if not platform_source:
                for value in kwdefaults.values():
                    capture_value(
                        value,
                        inspect_type_all_members=inspect_type_all_members,
                    )
            kwdefault_items = tuple(sorted(kwdefaults.items()))
        else:
            reject_mutable_state()
        function_locks.append(
            _RuntimeFunctionLock(
                function=function,
                code=function.__code__,
                defaults=defaults,
                kwdefaults=kwdefaults,
                kwdefault_items=kwdefault_items,
                tracks_defaults=True,
            )
        )
        instructions = tuple(get_instructions(function))
        if (
            not platform_source
            and not stdlib_source
            and any(
                type(constant) is CodeType for constant in function.__code__.co_consts
            )
        ):
            reject_mutable_state(
                f"{function.__module__}.{function.__qualname__} uses nested code"
            )
        if any(
            instruction.opname in _UNSAFE_IMPORT_OPNAMES for instruction in instructions
        ):
            reject_mutable_state()
        if owner is not None and function.__code__.co_argcount:
            receiver_name = function.__code__.co_varnames[0]
            receiver_attribute_indexes = tuple(
                index
                for index, instruction in enumerate(instructions[:-1])
                if instruction.opname == "LOAD_FAST"
                and instruction.argval == receiver_name
                and instructions[index + 1].opname in {"LOAD_ATTR", "LOAD_METHOD"}
                and type(instructions[index + 1].argval) is str
            )
            for index in receiver_attribute_indexes:
                name = instructions[index + 1].argval
                capture_class_attribute(
                    owner,
                    name,
                    allow_mutable_state=allow_mutable_state,
                    inspect_type_all_members=inspect_type_all_members,
                    context=(
                        f"{function.__module__}.{function.__qualname__} uses "
                        f"receiver attribute {name!r}"
                    ),
                )
                resolved = _runtime_class_attribute(owner, name)
                if resolved is None:
                    continue
                try:
                    value = getattr(owner, name)
                except (AttributeError, TypeError) as exc:
                    raise TypeError(
                        "factory must support safe registry snapshotting"
                    ) from exc
                found_attribute = capture_attribute_path(
                    value,
                    instructions,
                    index + 1,
                    allow_mutable_state=allow_mutable_state,
                    inspect_type_all_members=inspect_type_all_members,
                    context=f"{function.__module__}.{function.__qualname__}",
                )
                if (
                    type(value) is ModuleType
                    and not found_attribute
                    and not used_only_for_identity_comparison(instructions, index + 1)
                ):
                    reject_mutable_state(
                        f"{function.__module__}.{function.__qualname__} uses "
                        f"receiver module attribute {name!r} dynamically"
                    )
            if receiver_attribute_indexes:
                capture_class_attribute(
                    owner,
                    "__getattribute__",
                    allow_mutable_state=allow_mutable_state,
                )
        for index, instruction in enumerate(instructions):
            if instruction.opname != "LOAD_GLOBAL":
                continue
            name = instruction.argval
            if type(name) is not str:
                raise TypeError("factory must support safe registry snapshotting")
            if name in function.__globals__:
                namespace = function.__globals__
            else:
                namespace = function.__builtins__
            if name not in namespace:
                raise TypeError("factory must support safe registry snapshotting")
            value = namespace[name]
            global_locks.append(
                _RuntimeGlobalLock(
                    namespace=namespace,
                    name=name,
                    value=value,
                )
            )
            if type(value) is ModuleType:
                found_attribute = capture_attribute_path(
                    value,
                    instructions,
                    index,
                    allow_mutable_state=allow_mutable_state,
                    inspect_type_all_members=inspect_type_all_members,
                    context=f"{function.__module__}.{function.__qualname__}",
                )
                if not found_attribute and not used_only_for_identity_comparison(
                    instructions, index
                ):
                    reject_mutable_state()
            else:
                trusted_stdlib_dynamic_builtin = (
                    type(value) is BuiltinFunctionType
                    and value in _UNSAFE_DYNAMIC_BUILTINS
                    and (platform_source or _is_stdlib_source_function(function))
                )
                if not trusted_stdlib_dynamic_builtin:
                    capture_value(
                        value,
                        allow_mutable_state=allow_mutable_state,
                        inspect_type_all_members=inspect_type_all_members,
                        inspect_type_construction=(
                            not isinstance(value, type)
                            or (
                                instruction.argrepr.startswith("NULL + ")
                                and (
                                    index + 1 >= len(instructions)
                                    or instructions[index + 1].opname
                                    not in {"LOAD_ATTR", "LOAD_METHOD"}
                                )
                            )
                        ),
                        context=(
                            f"{function.__module__}.{function.__qualname__} uses "
                            f"global {name!r}"
                        ),
                    )
                capture_attribute_path(
                    value,
                    instructions,
                    index,
                    allow_mutable_state=allow_mutable_state,
                    inspect_type_all_members=inspect_type_all_members,
                    context=f"{function.__module__}.{function.__qualname__}",
                )
        if function.__closure__ is not None:
            closure_by_name = dict(
                zip(function.__code__.co_freevars, function.__closure__, strict=True)
            )
            for cell in function.__closure__:
                try:
                    value = cell.cell_contents
                except ValueError as exc:
                    raise TypeError(
                        "factory must support safe registry snapshotting"
                    ) from exc
                cell_locks.append(_RuntimeCellLock(cell=cell, value=value))
                if type(value) is not ModuleType:
                    capture_value(
                        value,
                        allow_mutable_state=allow_mutable_state,
                        inspect_type_all_members=inspect_type_all_members,
                    )
            for index, instruction in enumerate(instructions):
                if instruction.opname != "LOAD_DEREF":
                    continue
                name = instruction.argval
                if type(name) is not str or name not in closure_by_name:
                    continue
                cell = closure_by_name[name]
                try:
                    value = cell.cell_contents
                except ValueError as exc:
                    raise TypeError(
                        "factory must support safe registry snapshotting"
                    ) from exc
                found_attribute = capture_attribute_path(
                    value,
                    instructions,
                    index,
                    allow_mutable_state=allow_mutable_state,
                    inspect_type_all_members=inspect_type_all_members,
                    context=f"{function.__module__}.{function.__qualname__}",
                )
                if (
                    type(value) is ModuleType
                    and not found_attribute
                    and (
                        index + 1 >= len(instructions)
                        or instructions[index + 1].opname != "IS_OP"
                    )
                ):
                    reject_mutable_state()

    try:
        factory_state = _snapshot_runtime_state(factory)
    except (AttributeError, TypeError, ValueError):
        reject_mutable_state()
    state_locks.append(_RuntimeStateLock(value=factory, snapshot=factory_state))
    capture_type_behavior(type(factory))
    for snapshot_method in (
        "__copy__",
        "__deepcopy__",
        "__getstate__",
        "__reduce__",
        "__reduce_ex__",
        "__setstate__",
    ):
        capture_class_attribute(
            type(factory),
            snapshot_method,
            allow_mutable_state=False,
        )
    capture_function(
        call_descriptor,
        owner=type(factory),
        inspect_external=True,
    )
    return _StrictFactoryRuntimeLock(
        call_owner=call_owner,
        call_descriptor=call_descriptor,
        functions=tuple(function_locks),
        types=tuple(type_locks),
        globals=tuple(global_locks),
        attributes=tuple(attribute_locks),
        class_attributes=tuple(class_attribute_locks),
        cells=tuple(cell_locks),
        states=tuple(state_locks),
    )


def _runtime_code_members_match(
    expected: tuple[_RuntimeCodeMember, ...],
    current: tuple[_RuntimeCodeMember, ...],
) -> bool:
    return len(expected) == len(current) and all(
        expected_member.path == current_member.path
        and expected_member.descriptor is current_member.descriptor
        and expected_member.function is current_member.function
        and expected_member.code is current_member.code
        for expected_member, current_member in zip(expected, current, strict=True)
    )


def _runtime_type_namespace_members_match(
    expected: tuple[tuple[str, object], ...],
    current: tuple[tuple[str, object], ...],
) -> bool:
    return len(expected) == len(current) and all(
        expected_name == current_name and expected_value is current_value
        for (expected_name, expected_value), (current_name, current_value) in zip(
            expected,
            current,
            strict=True,
        )
    )


def _validate_strict_factory_runtime_lock(
    lock: _StrictFactoryRuntimeLock,
) -> None:
    if lock.call_owner.__dict__.get("__call__") is not lock.call_descriptor:
        raise ValueError("strict factory runtime binding mismatch")
    for item in lock.functions:
        if item.function.__code__ is not item.code:
            raise ValueError("strict factory runtime binding mismatch")
        if item.tracks_defaults and (
            item.function.__defaults__ is not item.defaults
            or item.function.__kwdefaults__ is not item.kwdefaults
            or (
                item.kwdefaults is not None
                and (
                    tuple(sorted(item.kwdefaults))
                    != tuple(name for name, _value in item.kwdefault_items)
                    or any(
                        item.kwdefaults[name] is not value
                        for name, value in item.kwdefault_items
                    )
                )
            )
        ):
            raise ValueError("strict factory runtime binding mismatch")
    if any(
        item.value.__mro__ != item.mro_snapshot
        or not _runtime_code_members_match(
            item.code_members, _runtime_code_members(item.value)
        )
        or not _runtime_type_namespace_members_match(
            item.namespace_members,
            _runtime_type_namespace_members(item.value),
        )
        for item in lock.types
    ):
        raise ValueError("strict factory runtime binding mismatch")
    if any(item.namespace.get(item.name) is not item.value for item in lock.globals):
        raise ValueError("strict factory runtime binding mismatch")
    for item in lock.attributes:
        try:
            current = getattr(item.owner, item.name)
        except (AttributeError, TypeError) as exc:
            raise ValueError("strict factory runtime binding mismatch") from exc
        if current is not item.value:
            raise ValueError("strict factory runtime binding mismatch")
    for item in lock.class_attributes:
        resolved = _runtime_class_attribute(item.lookup_owner, item.name)
        defining_owner = None if resolved is None else resolved[0]
        descriptor = None if resolved is None else resolved[1]
        if (
            defining_owner is not item.defining_owner
            or descriptor is not item.descriptor
        ):
            raise ValueError("strict factory runtime binding mismatch")
    for item in lock.cells:
        try:
            current = item.cell.cell_contents
        except ValueError as exc:
            raise ValueError("strict factory runtime binding mismatch") from exc
        if current is not item.value:
            raise ValueError("strict factory runtime binding mismatch")
    for item in lock.states:
        try:
            current_snapshot = _snapshot_runtime_state(item.value)
        except (AttributeError, TypeError, ValueError) as exc:
            raise ValueError("strict factory runtime binding mismatch") from exc
        if current_snapshot != item.snapshot:
            raise ValueError("strict factory runtime binding mismatch")


def _validate_strict_factory_form(factory: object) -> None:
    if isinstance(factory, (BuiltinFunctionType, type)):
        raise TypeError("strict factory must be an immutable callable instance")
    if not isinstance(factory, FunctionType):
        return
    if factory.__closure__ is not None:
        raise TypeError("strict factory must not use a function closure")
    if factory.__defaults__ or factory.__kwdefaults__:
        raise TypeError("strict factory must not use mutable function defaults")
    raise TypeError("strict factory must be an immutable callable instance")


def _reachable_stateful_object_ids(value: object) -> frozenset[int]:
    """Return identities whose state must not be shared by a strict snapshot."""

    stateful_ids: set[int] = set()
    visited_ids: set[int] = set()

    def visit(current: object) -> None:
        current_type = type(current)
        if current_type in _IMMUTABLE_STATE_ATOM_TYPES:
            return
        current_id = id(current)
        if current_id in visited_ids:
            return
        visited_ids.add(current_id)
        if isinstance(current, tuple):
            for item in tuple.__iter__(current):
                visit(item)
            if current_type is tuple:
                return
        elif isinstance(current, frozenset):
            for item in frozenset.__iter__(current):
                visit(item)
            if current_type is frozenset:
                return

        stateful_ids.add(current_id)
        if isinstance(current, dict):
            for key, item in dict.items(current):
                visit(key)
                visit(item)
            if current_type is dict:
                return
        elif isinstance(current, list):
            for item in list.__iter__(current):
                visit(item)
            if current_type is list:
                return
        elif isinstance(current, set):
            for item in set.__iter__(current):
                visit(item)
            if current_type is set:
                return
        elif isinstance(current, bytearray) and current_type is bytearray:
            return

        try:
            instance_state = object.__getattribute__(current, "__dict__")
        except (AttributeError, TypeError):
            instance_state = None
        if type(instance_state) is dict:
            visit(instance_state)

        for _owner, _storage_name, descriptor in _declared_slot_descriptors(
            current_type
        ):
            try:
                slot_value = descriptor.__get__(current, current_type)
            except AttributeError:
                continue
            except TypeError as exc:
                raise TypeError("unsupported runtime state") from exc
            visit(slot_value)

    visit(value)
    return frozenset(stateful_ids)


def validate_registry_id(value: str) -> str:
    """Accept only a reviewed ``name/vN`` identifier, never executable text."""

    if type(value) is not str or not _REGISTRY_ID_RE.fullmatch(value):
        raise ValueError(f"invalid registry ID: {value!r}")
    return value


@dataclass(frozen=True)
class SourceLock:
    source_id: str
    source_sha256: str

    def __post_init__(self) -> None:
        if type(self.source_id) is not str or not _SOURCE_ID_RE.fullmatch(
            self.source_id
        ):
            raise ValueError(f"invalid reviewed source ID: {self.source_id!r}")
        require_sha256(self.source_sha256, field_name="source_sha256")


class Factory(Protocol[T_co]):
    def __call__(self) -> T_co: ...


@dataclass(frozen=True)
class FactoryRegistration(Generic[T]):
    registry_id: str
    source_lock: SourceLock
    factory: Callable[[], T]
    require_fresh_product: bool = False

    def __post_init__(self) -> None:
        validate_registry_id(self.registry_id)
        if type(self.source_lock) is not SourceLock:
            raise TypeError("source_lock must be SourceLock")
        if not callable(self.factory):
            raise TypeError("factory must be callable")
        if type(self.require_fresh_product) is not bool:
            raise TypeError("require_fresh_product must be a boolean")


class ReviewedRegistry(Generic[T]):
    """An immutable lookup table assembled from reviewed source registrations."""

    __slots__ = ("_by_id", "_ids", "_strict_factory_runtime_locks")

    def __setattr__(self, name: str, value: object) -> None:
        if name in self.__slots__ and hasattr(self, name):
            raise AttributeError("ReviewedRegistry is immutable")
        object.__setattr__(self, name, value)

    def __init__(self, registrations: Sequence[FactoryRegistration[T]]) -> None:
        if type(registrations) not in (list, tuple):
            raise TypeError("registrations must be a list or tuple")
        by_id: dict[str, FactoryRegistration[T]] = {}
        strict_factory_runtime_locks: dict[str, _StrictFactoryRuntimeLock] = {}
        ordered_ids: list[str] = []
        for registration in registrations:
            if type(registration) is not FactoryRegistration:
                raise TypeError(
                    "registry values must be exact FactoryRegistration instances"
                )
            registry_id = registration.registry_id
            if registry_id in by_id:
                raise ValueError(f"duplicate registry ID: {registry_id}")
            snapshot = self._snapshot(registration)
            by_id[registry_id] = snapshot
            if snapshot.require_fresh_product:
                strict_factory_runtime_locks[registry_id] = (
                    _capture_strict_factory_runtime_lock(snapshot.factory)
                )
            ordered_ids.append(registry_id)
        self._by_id = MappingProxyType(by_id)
        self._ids = tuple(ordered_ids)
        self._strict_factory_runtime_locks = MappingProxyType(
            strict_factory_runtime_locks
        )

    @staticmethod
    def _snapshot(
        registration: FactoryRegistration[T],
    ) -> FactoryRegistration[T]:
        original_state_ids: frozenset[int] = frozenset()
        original_structural_state: object | None = None
        if registration.require_fresh_product:
            _validate_strict_factory_form(registration.factory)
            original_state_ids = _reachable_stateful_object_ids(registration.factory)
            try:
                original_structural_state = _snapshot_runtime_state(
                    registration.factory,
                    bind_identity=False,
                )
            except (AttributeError, TypeError, ValueError) as exc:
                raise TypeError(
                    "factory must support safe registry snapshotting"
                ) from exc
        try:
            factory = copy.deepcopy(registration.factory)
        except (TypeError, ValueError) as exc:
            raise TypeError("factory must support safe registry snapshotting") from exc
        if factory is registration.factory and not isinstance(
            factory,
            (BuiltinFunctionType, FunctionType, type),
        ):
            raise TypeError("factory must support safe registry snapshotting")
        if registration.require_fresh_product and type(factory) is not type(
            registration.factory
        ):
            raise TypeError("factory must support safe registry snapshotting")
        if (
            registration.require_fresh_product
            and original_state_ids
            and original_state_ids & _reachable_stateful_object_ids(factory)
        ):
            raise TypeError("factory must support safe registry snapshotting")
        if registration.require_fresh_product:
            try:
                copied_structural_state = _snapshot_runtime_state(
                    factory,
                    bind_identity=False,
                )
            except (AttributeError, TypeError, ValueError) as exc:
                raise TypeError(
                    "factory must support safe registry snapshotting"
                ) from exc
            if copied_structural_state != original_structural_state:
                raise TypeError("factory must support safe registry snapshotting")
        return FactoryRegistration(
            registry_id=registration.registry_id,
            source_lock=SourceLock(
                source_id=registration.source_lock.source_id,
                source_sha256=registration.source_lock.source_sha256,
            ),
            factory=factory,
            require_fresh_product=registration.require_fresh_product,
        )

    @property
    def ids(self) -> tuple[str, ...]:
        return self._ids

    def resolve(
        self, registry_id: str, *, expected_source_lock: SourceLock | None = None
    ) -> FactoryRegistration[T]:
        validate_registry_id(registry_id)
        if (
            expected_source_lock is not None
            and type(expected_source_lock) is not SourceLock
        ):
            raise TypeError("expected_source_lock must be SourceLock")
        try:
            registration = self._by_id[registry_id]
        except KeyError as exc:
            raise KeyError(f"unknown registry ID: {registry_id}") from exc
        if (
            expected_source_lock is not None
            and registration.source_lock != expected_source_lock
        ):
            raise ValueError(f"source-lock mismatch for registry ID: {registry_id}")
        runtime_lock = self._strict_factory_runtime_locks.get(registry_id)
        if runtime_lock is not None:
            _validate_strict_factory_runtime_lock(runtime_lock)
        snapshot = self._snapshot(registration)
        if runtime_lock is not None:
            _validate_strict_factory_runtime_lock(runtime_lock)
        return snapshot

    def create(
        self, registry_id: str, *, expected_source_lock: SourceLock | None = None
    ) -> T:
        runtime_lock = self._strict_factory_runtime_locks.get(registry_id)
        if runtime_lock is not None:
            _validate_strict_factory_runtime_lock(runtime_lock)
        registration = self.resolve(
            registry_id, expected_source_lock=expected_source_lock
        )
        created = registration.factory()
        if registration.require_fresh_product:
            if runtime_lock is not None:
                _validate_strict_factory_runtime_lock(runtime_lock)
            independent_probe = registration.factory()
            if runtime_lock is not None:
                _validate_strict_factory_runtime_lock(runtime_lock)
            if created is independent_probe:
                raise ValueError("factory must return a fresh independent product")
        factory_identity = getattr(created, "adapter_id", None)
        if (
            factory_identity is not None
            and factory_identity != registration.registry_id
        ):
            raise ValueError(
                f"factory identity mismatch for registry ID: {registration.registry_id}"
            )
        if runtime_lock is not None:
            _validate_strict_factory_runtime_lock(runtime_lock)
        return created
