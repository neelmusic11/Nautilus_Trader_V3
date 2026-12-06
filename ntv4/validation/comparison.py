"""Strategy-neutral, exact field classification for source-bound outcomes."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from typing import Final

from .canonical import canonical_json_bytes, load_json_strict


REPORT_SCHEMA_VERSION: Final = "nt-v4-deployed-delta-report/v1"
_SHA40_RE = re.compile(r"[0-9a-f]{40}\Z")
_MISSING = object()


def _required_text(value: object, field_name: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{field_name} must be a nonempty exact string")
    return value


@dataclass(frozen=True, slots=True)
class ComparisonSourceIdentity:
    """Immutable Git and binding identity for one compared source."""

    repository: str
    commit: str
    tree: str
    source_binding_id: str

    def __post_init__(self) -> None:
        _required_text(self.repository, "repository")
        _required_text(self.source_binding_id, "source_binding_id")
        for value, name in ((self.commit, "commit"), (self.tree, "tree")):
            if type(value) is not str or _SHA40_RE.fullmatch(value) is None:
                raise ValueError(f"{name} must be a lowercase 40-character Git ID")

    def to_dict(self) -> dict[str, str]:
        return {
            "commit": self.commit,
            "repository": self.repository,
            "source_binding_id": self.source_binding_id,
            "tree": self.tree,
        }


@dataclass(frozen=True, slots=True)
class ExactDeltaReport:
    """Canonical immutable report with no aggregate economic judgment."""

    _canonical_bytes: bytes

    def __post_init__(self) -> None:
        if type(self._canonical_bytes) is not bytes:
            raise TypeError("canonical report must be exact bytes")
        document = load_json_strict(self._canonical_bytes)
        if type(document) is not dict or document.get("schema_version") != (
            REPORT_SCHEMA_VERSION
        ):
            raise ValueError("invalid exact delta report")
        if canonical_json_bytes(document) != self._canonical_bytes:
            raise ValueError("exact delta report is not canonical")

    @property
    def canonical_bytes(self) -> bytes:
        return self._canonical_bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self._canonical_bytes).hexdigest()

    def to_dict(self) -> dict[str, object]:
        document = load_json_strict(self._canonical_bytes)
        if type(document) is not dict:
            raise RuntimeError("canonical report root changed type")
        return document


def _escape_pointer_component(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


def _decode_pointer_component(value: str) -> str:
    decoded: list[str] = []
    index = 0
    while index < len(value):
        character = value[index]
        if character != "~":
            decoded.append(character)
            index += 1
            continue
        if index + 1 >= len(value) or value[index + 1] not in {"0", "1"}:
            raise ValueError("not_comparable path is not a canonical JSON pointer")
        decoded.append("~" if value[index + 1] == "0" else "/")
        index += 2
    return "".join(decoded)


def _resolve_pointer(document: object, pointer: str) -> tuple[str, object]:
    if type(pointer) is not str or not pointer.startswith("/"):
        raise ValueError("not_comparable path must be a non-root JSON pointer")
    current = document
    for raw_component in pointer[1:].split("/"):
        component = _decode_pointer_component(raw_component)
        if type(current) is dict:
            if component not in current:
                return "missing", _MISSING
            current = current[component]
            continue
        if type(current) is list:
            if (
                not component.isascii()
                or not component.isdigit()
                or (len(component) > 1 and component.startswith("0"))
            ):
                return "invalid", _MISSING
            index = int(component)
            if index >= len(current):
                return "missing", _MISSING
            current = current[index]
            continue
        return "invalid", _MISSING
    return "present", current


def _is_container(value: object) -> bool:
    return type(value) in (dict, list)


def _validate_not_comparable(
    declarations: object,
    baseline: dict[str, object],
    deployed: dict[str, object],
) -> dict[str, str]:
    if declarations is None:
        return {}
    if type(declarations) is not dict:
        raise TypeError("not_comparable must be an exact object")
    validated: dict[str, str] = {}
    for pointer, reason in declarations.items():
        if type(pointer) is not str or type(reason) is not str or not reason:
            raise ValueError("not_comparable declarations require exact text")
        baseline_status, baseline_value = _resolve_pointer(baseline, pointer)
        deployed_status, deployed_value = _resolve_pointer(deployed, pointer)
        if "invalid" in {baseline_status, deployed_status}:
            raise ValueError("not_comparable path descends through a scalar")
        if baseline_status == deployed_status == "missing":
            raise ValueError("not_comparable path is absent from both documents")
        for status, value in (
            (baseline_status, baseline_value),
            (deployed_status, deployed_value),
        ):
            if status == "present" and _is_container(value):
                raise ValueError("not_comparable path must identify a leaf")
        validated[pointer] = reason
    return validated


def _value_hash(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _record(
    *,
    path: str,
    baseline_value: object,
    deployed_value: object,
    classification: str,
    reason: str,
    baseline_source: ComparisonSourceIdentity,
    deployed_source: ComparisonSourceIdentity,
) -> dict[str, object]:
    baseline_present = baseline_value is not _MISSING
    deployed_present = deployed_value is not _MISSING
    return {
        "baseline_present": baseline_present,
        "baseline_source": baseline_source.to_dict(),
        "baseline_value": baseline_value if baseline_present else None,
        "baseline_value_sha256": (
            _value_hash(baseline_value) if baseline_present else None
        ),
        "classification": classification,
        "deployed_present": deployed_present,
        "deployed_source": deployed_source.to_dict(),
        "deployed_value": deployed_value if deployed_present else None,
        "deployed_value_sha256": (
            _value_hash(deployed_value) if deployed_present else None
        ),
        "path": path,
        "reason": reason,
    }


def build_exact_delta_report(
    *,
    baseline: dict[str, object],
    deployed: dict[str, object],
    baseline_source: ComparisonSourceIdentity,
    deployed_source: ComparisonSourceIdentity,
    not_comparable: dict[str, str] | None = None,
) -> ExactDeltaReport:
    """Classify every canonical leaf using strict byte equality only."""

    if type(baseline) is not dict or type(deployed) is not dict:
        raise TypeError("comparison documents must be exact objects")
    if (
        type(baseline_source) is not ComparisonSourceIdentity
        or type(deployed_source) is not ComparisonSourceIdentity
    ):
        raise TypeError("comparison sources must be exact identities")
    if baseline_source == deployed_source:
        raise ValueError("comparison source identities must be distinct")
    canonical_json_bytes(baseline)
    canonical_json_bytes(deployed)
    declarations = _validate_not_comparable(
        not_comparable,
        baseline,
        deployed,
    )
    fields: list[dict[str, object]] = []

    def walk(path: str, baseline_value: object, deployed_value: object) -> None:
        if path in declarations:
            fields.append(
                _record(
                    path=path,
                    baseline_value=baseline_value,
                    deployed_value=deployed_value,
                    classification="not_comparable",
                    reason=declarations[path],
                    baseline_source=baseline_source,
                    deployed_source=deployed_source,
                )
            )
            return

        baseline_present = baseline_value is not _MISSING
        deployed_present = deployed_value is not _MISSING
        if not baseline_present or not deployed_present:
            present_value = baseline_value if baseline_present else deployed_value
            if type(present_value) is dict and present_value:
                for key in sorted(present_value):
                    component = _escape_pointer_component(key)
                    child_path = f"{path}/{component}"
                    walk(
                        child_path,
                        present_value[key] if baseline_present else _MISSING,
                        present_value[key] if deployed_present else _MISSING,
                    )
                return
            if type(present_value) is list and present_value:
                for index, child in enumerate(present_value):
                    child_path = f"{path}/{index}"
                    walk(
                        child_path,
                        child if baseline_present else _MISSING,
                        child if deployed_present else _MISSING,
                    )
                return
            absent_side = "deployed" if baseline_present else "baseline"
            fields.append(
                _record(
                    path=path,
                    baseline_value=baseline_value,
                    deployed_value=deployed_value,
                    classification="not_comparable",
                    reason=f"field_absent_from_{absent_side}",
                    baseline_source=baseline_source,
                    deployed_source=deployed_source,
                )
            )
            return

        if type(baseline_value) is dict and type(deployed_value) is dict:
            keys = sorted(set(baseline_value) | set(deployed_value))
            if keys:
                for key in keys:
                    component = _escape_pointer_component(key)
                    walk(
                        f"{path}/{component}",
                        baseline_value.get(key, _MISSING),
                        deployed_value.get(key, _MISSING),
                    )
                return
        elif type(baseline_value) is list and type(deployed_value) is list:
            length = max(len(baseline_value), len(deployed_value))
            if length:
                for index in range(length):
                    walk(
                        f"{path}/{index}",
                        (
                            baseline_value[index]
                            if index < len(baseline_value)
                            else _MISSING
                        ),
                        (
                            deployed_value[index]
                            if index < len(deployed_value)
                            else _MISSING
                        ),
                    )
                return

        equal = canonical_json_bytes(baseline_value) == canonical_json_bytes(
            deployed_value
        )
        fields.append(
            _record(
                path=path,
                baseline_value=baseline_value,
                deployed_value=deployed_value,
                classification="equal" if equal else "changed",
                reason=(
                    "exact_canonical_match" if equal else "exact_canonical_difference"
                ),
                baseline_source=baseline_source,
                deployed_source=deployed_source,
            )
        )

    walk("", baseline, deployed)
    if not fields or any(field["path"] == "" for field in fields):
        raise ValueError("comparison documents must contain at least one field")
    document = {
        "field_count": len(fields),
        "fields": fields,
        "schema_version": REPORT_SCHEMA_VERSION,
    }
    return ExactDeltaReport(canonical_json_bytes(document))


__all__ = [
    "ComparisonSourceIdentity",
    "ExactDeltaReport",
    "REPORT_SCHEMA_VERSION",
    "build_exact_delta_report",
]
