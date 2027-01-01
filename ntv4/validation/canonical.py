"""Strict canonical primitives for validation identities and artifacts.

The validation kernel represents exact decimals and unsigned 64-bit values as
strings.  JSON numbers are intentionally limited to integers in the I-JSON
safe range; calculated binary floats use :func:`canonical_float_hex` instead
of flowing through a JSON encoder with implementation-dependent formatting.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from types import MappingProxyType
from typing import TypeAlias


MAX_JSON_COUNT = (1 << 53) - 1
MAX_U64 = (1 << 64) - 1
ROW_STREAM_HASH_PREFIX = b"nt-v4-validation-row-stream/v1\0"

JSONScalar: TypeAlias = None | bool | int | str
JSONValue: TypeAlias = JSONScalar | Mapping[str, "JSONValue"] | Sequence["JSONValue"]

_DECIMAL_INPUT_RE = re.compile(r"^-?[0-9]+(?:\.[0-9]+)?$")
_CANONICAL_DECIMAL_RE = re.compile(r"^-?(?:0|[1-9][0-9]*)(?:\.[0-9]*[1-9])?$")
_U64_RE = re.compile(r"^(?:0|[1-9][0-9]*)$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DOMAIN_RE = re.compile(r"^[a-z0-9][a-z0-9._/-]*$")
_UTC_TIMESTAMP_RE = re.compile(
    r"^(?P<year>[0-9]{4})-(?P<month>[0-9]{2})-(?P<day>[0-9]{2})"
    r"T(?P<hour>[0-9]{2}):(?P<minute>[0-9]{2}):(?P<second>[0-9]{2})"
    r"(?P<fraction>\.[0-9]{1,9})?Z$"
)


class CanonicalizationError(ValueError):
    """A value cannot be represented by the supported canonical profile."""


class DuplicateKeyError(CanonicalizationError):
    """A serialized object contains a duplicate member name."""


def _require_unicode_scalar_string(value: str) -> str:
    if type(value) is not str:
        raise CanonicalizationError("JSON strings must be exact built-in strings")
    for character in value:
        if 0xD800 <= ord(character) <= 0xDFFF:
            raise CanonicalizationError("lone Unicode surrogate is not valid JSON")
    return value


def _utf16_sort_key(value: str) -> bytes:
    return value.encode("utf-16-be")


def _canonical_json_value(value: object) -> object:
    if value is None or type(value) is bool:
        return value
    if type(value) is str:
        return _require_unicode_scalar_string(value)
    if type(value) is int:
        if abs(value) > MAX_JSON_COUNT:
            raise CanonicalizationError(
                f"JSON integer exceeds the I-JSON safe range: {value}"
            )
        return value
    if type(value) is float:
        raise CanonicalizationError(
            "binary floats are unsupported in canonical JSON; use float.hex() strings"
        )
    if type(value) in (dict, MappingProxyType):
        items = tuple(value.items())
        for key, _ in items:
            if type(key) is not str:
                raise CanonicalizationError("JSON object keys must be strings")
            _require_unicode_scalar_string(key)
        return {
            key: _canonical_json_value(item)
            for key, item in sorted(items, key=lambda pair: _utf16_sort_key(pair[0]))
        }
    if type(value) in (list, tuple):
        return [_canonical_json_value(item) for item in value]
    raise CanonicalizationError(
        f"unsupported canonical JSON type: {type(value).__name__}"
    )


def canonical_json_bytes(value: object) -> bytes:
    """Return the supported RFC 8785/JCS-compatible UTF-8 representation.

    The supported profile excludes binary-float JSON numbers so that the
    standard library cannot silently produce a non-JCS number representation.
    """

    normalized = _canonical_json_value(value)
    encoded = json.dumps(
        normalized,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("utf-8")
    if encoded.startswith(b"\xef\xbb\xbf") or encoded.endswith(b"\n"):
        raise AssertionError("canonical encoder produced forbidden framing")
    return encoded


def _reject_json_constant(token: str) -> object:
    raise CanonicalizationError(f"non-finite JSON token is forbidden: {token}")


def _parse_json_integer(token: str) -> int:
    value = int(token)
    if abs(value) > MAX_JSON_COUNT:
        raise CanonicalizationError(
            f"JSON integer exceeds the I-JSON safe range: {token}"
        )
    return value


def _reject_json_float(token: str) -> object:
    raise CanonicalizationError(
        f"JSON decimal/exponent number is unsupported; encode it as a string: {token}"
    )


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKeyError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load_json_strict(document: str | bytes) -> object:
    """Parse JSON after rejecting BOMs, duplicate keys, and unsafe numbers."""

    if type(document) is bytes:
        try:
            text = document.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise CanonicalizationError("JSON is not valid UTF-8") from exc
    elif type(document) is str:
        text = document
    else:
        raise TypeError("JSON document must be str or bytes")
    if text.startswith("\ufeff"):
        raise CanonicalizationError("JSON BOM is forbidden")
    try:
        parsed = json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_json_constant,
            parse_int=_parse_json_integer,
            parse_float=_reject_json_float,
        )
    except json.JSONDecodeError as exc:
        raise CanonicalizationError(f"invalid JSON: {exc.msg}") from exc
    _canonical_json_value(parsed)
    return parsed


def normalize_decimal_string(value: str) -> str:
    """Normalize an exact base-10 string without parsing a binary float."""

    if type(value) is not str:
        raise TypeError("decimal value must be a string")
    if not _DECIMAL_INPUT_RE.fullmatch(value):
        raise CanonicalizationError(f"invalid decimal string: {value!r}")
    negative = value.startswith("-")
    unsigned = value[1:] if negative else value
    integer, separator, fraction = unsigned.partition(".")
    integer = integer.lstrip("0") or "0"
    if separator:
        fraction = fraction.rstrip("0")
    if integer == "0" and not fraction:
        return "0"
    normalized = integer if not fraction else f"{integer}.{fraction}"
    return f"-{normalized}" if negative else normalized


def require_canonical_decimal(value: str) -> str:
    """Validate the exact normalized decimal-string grammar."""

    normalized = normalize_decimal_string(value)
    if value != normalized or not _CANONICAL_DECIMAL_RE.fullmatch(value):
        raise CanonicalizationError(f"decimal string is not canonical: {value!r}")
    return value


def require_u64_string(value: str) -> str:
    """Validate an unsigned 64-bit value in canonical base-10 string form."""

    if type(value) is not str:
        raise TypeError("unsigned 64-bit value must be a string")
    if not _U64_RE.fullmatch(value):
        raise CanonicalizationError(f"invalid unsigned 64-bit string: {value!r}")
    if int(value) > MAX_U64:
        raise CanonicalizationError(f"unsigned 64-bit value overflows: {value}")
    return value


def validate_json_count(value: int) -> int:
    """Validate a nonnegative count that round-trips through I-JSON."""

    if type(value) is not int:
        raise TypeError("JSON count must be an integer")
    if not 0 <= value <= MAX_JSON_COUNT:
        raise CanonicalizationError(f"JSON count is out of range: {value}")
    return value


def canonical_float_hex(value: float) -> str:
    """Encode an allowed calculated binary float exactly and in lowercase."""

    if type(value) is not float:
        raise TypeError("calculated float must be a binary float")
    if not math.isfinite(value):
        raise CanonicalizationError("calculated float must be finite")
    return value.hex().lower()


def require_sha256(value: str, *, field_name: str = "sha256") -> str:
    """Validate a lowercase SHA-256 digest."""

    if type(value) is not str or not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be 64 lowercase hexadecimal characters")
    return value


def require_canonical_utc_timestamp(value: str) -> str:
    """Validate a minimal RFC 3339 UTC timestamp with at most nanoseconds."""

    if type(value) is not str:
        raise TypeError("timestamp must be a string")
    match = _UTC_TIMESTAMP_RE.fullmatch(value)
    if match is None:
        raise CanonicalizationError(
            f"timestamp is not canonical RFC 3339 UTC: {value!r}"
        )
    try:
        date(
            int(match.group("year")),
            int(match.group("month")),
            int(match.group("day")),
        )
    except ValueError as exc:
        raise CanonicalizationError(f"timestamp date is invalid: {value!r}") from exc
    if int(match.group("hour")) > 23 or int(match.group("minute")) > 59:
        raise CanonicalizationError(f"timestamp time is invalid: {value!r}")
    if int(match.group("second")) > 59:
        raise CanonicalizationError(f"timestamp second is invalid: {value!r}")
    fraction = match.group("fraction")
    if fraction is not None and fraction.endswith("0"):
        raise CanonicalizationError(
            f"timestamp fraction has noncanonical trailing zero: {value!r}"
        )
    return value


def _domain_prefix(domain: str) -> bytes:
    if type(domain) is not str or not _DOMAIN_RE.fullmatch(domain):
        raise ValueError(f"invalid hash domain: {domain!r}")
    domain_bytes = domain.encode("ascii")
    return b"nt-v4\x00" + len(domain_bytes).to_bytes(4, "big") + domain_bytes


def length_prefixed_hash(domain: str, chunks: Iterable[bytes]) -> str:
    """Hash a domain-separated stream with unsigned 64-bit length framing."""

    digest = hashlib.sha256(_domain_prefix(domain))
    for chunk in chunks:
        if type(chunk) is not bytes:
            raise TypeError("hash chunks must be bytes")
        digest.update(len(chunk).to_bytes(8, "big"))
        digest.update(chunk)
    return digest.hexdigest()


def row_stream_hash(rows: Iterable[bytes]) -> str:
    """Hash ordered row bytes with the exact validation row-stream preimage."""

    digest = hashlib.sha256(ROW_STREAM_HASH_PREFIX)
    saw_row = False
    for row_bytes in rows:
        if type(row_bytes) is not bytes:
            raise TypeError("row bytes must be bytes")
        saw_row = True
        digest.update(len(row_bytes).to_bytes(8, "big"))
        digest.update(row_bytes)
    if not saw_row:
        raise ValueError("row stream must contain at least one row")
    return digest.hexdigest()


def domain_hash(domain: str, payload: bytes) -> str:
    """Hash one byte payload in a named domain."""

    return length_prefixed_hash(domain, (payload,))


def canonical_json_hash(domain: str, value: object) -> str:
    """Hash the canonical JSON bytes of a supported value in a named domain."""

    return domain_hash(domain, canonical_json_bytes(value))


def canonical_id(kind: str, value: object) -> str:
    """Create a readable, domain-separated canonical content identity."""

    if type(kind) is not str or not re.fullmatch(r"[a-z][a-z0-9-]*", kind):
        raise ValueError(f"invalid identity kind: {kind!r}")
    digest = canonical_json_hash(f"identity/{kind}/v1", value)
    return f"{kind}:{digest}"
