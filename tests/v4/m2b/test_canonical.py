from __future__ import annotations

import math

import pytest

import ntv4.validation.canonical as canonical
from ntv4.validation.canonical import (
    MAX_JSON_COUNT,
    CanonicalizationError,
    DuplicateKeyError,
    canonical_float_hex,
    canonical_json_bytes,
    domain_hash,
    length_prefixed_hash,
    load_json_strict,
    normalize_decimal_string,
    require_canonical_decimal,
    require_canonical_utc_timestamp,
    require_u64_string,
    validate_json_count,
)


class TextSubclass(str):
    pass


class BytesSubclass(bytes):
    pass


class DictionarySubclass(dict[str, object]):
    pass


class ListSubclass(list[object]):
    pass


def test_canonical_json_is_utf8_sorted_compact_and_unterminated() -> None:
    encoded = canonical_json_bytes({"z": "café", "a": [True, None, 7]})

    assert encoded == b'{"a":[true,null,7],"z":"caf\xc3\xa9"}'
    assert not encoded.startswith(b"\xef\xbb\xbf")
    assert not encoded.endswith(b"\n")


def test_canonical_json_rejects_unsupported_or_unsafe_numbers() -> None:
    for value in (1.5, math.nan, math.inf, MAX_JSON_COUNT + 1):
        with pytest.raises(CanonicalizationError):
            canonical_json_bytes({"number": value})


@pytest.mark.parametrize(
    "value",
    (
        TextSubclass("value"),
        {TextSubclass("key"): "value"},
        DictionarySubclass({"key": "value"}),
        ListSubclass(("value",)),
    ),
)
def test_canonical_json_rejects_scalar_and_container_subclasses(
    value: object,
) -> None:
    with pytest.raises(CanonicalizationError):
        canonical_json_bytes(value)


class IntSubclass(int):
    pass


class RangeBypassingInt(int):
    def __abs__(self) -> int:
        return 0

    def __ge__(self, other: object) -> bool:
        return True

    def __le__(self, other: object) -> bool:
        return True


@pytest.mark.parametrize(
    "value", (IntSubclass(7), RangeBypassingInt(MAX_JSON_COUNT + 1))
)
def test_canonical_json_rejects_int_subclasses(value: int) -> None:
    with pytest.raises(CanonicalizationError):
        canonical_json_bytes({"number": value})


def test_strict_json_rejects_duplicate_keys_before_canonicalization() -> None:
    with pytest.raises(DuplicateKeyError, match="duplicate JSON key: a"):
        load_json_strict('{"a": 1, "a": 2}')


def test_strict_json_rejects_a_bom_and_non_finite_tokens() -> None:
    with pytest.raises(CanonicalizationError, match="BOM"):
        load_json_strict(b"\xef\xbb\xbf{}")
    with pytest.raises(CanonicalizationError, match="non-finite"):
        load_json_strict('{"value": NaN}')


@pytest.mark.parametrize(
    "document", (TextSubclass("{}"), BytesSubclass(b"{}"))
)
def test_strict_json_rejects_document_subclasses(document: object) -> None:
    with pytest.raises(TypeError, match="document must be str or bytes"):
        load_json_strict(document)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("raw", "normalized"),
    [
        ("000", "0"),
        ("-000.000", "0"),
        ("0012.3400", "12.34"),
        ("-12.500", "-12.5"),
    ],
)
def test_decimal_normalization_is_string_only_and_exact(
    raw: str, normalized: str
) -> None:
    assert normalize_decimal_string(raw) == normalized


@pytest.mark.parametrize("raw", ["1e3", "+1", ".5", "1.", " 1", "1_000"])
def test_decimal_normalization_rejects_non_decimal_forms(raw: str) -> None:
    with pytest.raises(CanonicalizationError):
        normalize_decimal_string(raw)


def test_canonical_decimal_validator_rejects_padded_and_negative_zero() -> None:
    assert require_canonical_decimal("0") == "0"
    assert require_canonical_decimal("-12.5") == "-12.5"
    for raw in ("00", "-0", "1.0", "01.2"):
        with pytest.raises(CanonicalizationError, match="not canonical"):
            require_canonical_decimal(raw)
    with pytest.raises(TypeError):
        normalize_decimal_string(1.5)  # type: ignore[arg-type]


@pytest.mark.parametrize("raw", ["-1", "+1", "01", "18446744073709551616"])
def test_unsigned_64_bit_strings_reject_sign_padding_and_overflow(raw: str) -> None:
    with pytest.raises(CanonicalizationError):
        require_u64_string(raw)


def test_unsigned_64_bit_strings_accept_only_canonical_base10() -> None:
    assert require_u64_string("0") == "0"
    assert require_u64_string("18446744073709551615") == "18446744073709551615"


@pytest.mark.parametrize(
    "operation",
    (
        lambda: normalize_decimal_string(TextSubclass("12.5")),
        lambda: require_canonical_decimal(TextSubclass("12.5")),
        lambda: require_u64_string(TextSubclass("12")),
        lambda: canonical.require_sha256(TextSubclass("a" * 64)),
        lambda: require_canonical_utc_timestamp(
            TextSubclass("2026-12-04T12:30:00Z")
        ),
        lambda: domain_hash(TextSubclass("requirements/v1"), b"payload"),
        lambda: canonical.canonical_id(TextSubclass("requirements"), {}),
    ),
)
def test_canonical_string_primitives_reject_str_subclasses(operation) -> None:
    with pytest.raises((TypeError, ValueError)):
        operation()


def test_json_counts_are_nonnegative_safe_integers() -> None:
    assert validate_json_count(MAX_JSON_COUNT) == MAX_JSON_COUNT
    for value in (-1, MAX_JSON_COUNT + 1, True, 1.0):
        with pytest.raises((TypeError, CanonicalizationError)):
            validate_json_count(value)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "value", (IntSubclass(7), RangeBypassingInt(MAX_JSON_COUNT + 1))
)
def test_json_counts_reject_int_subclasses(value: int) -> None:
    with pytest.raises(TypeError, match="integer"):
        validate_json_count(value)


class MisreportingFloat(float):
    def hex(self) -> str:
        return "0x0.0p+0"


def test_calculated_floats_use_lowercase_exact_hex_and_must_be_finite() -> None:
    assert canonical_float_hex(1.5) == "0x1.8000000000000p+0"
    assert canonical_float_hex(-0.0) == "-0x0.0p+0"
    with pytest.raises(CanonicalizationError):
        canonical_float_hex(math.inf)
    with pytest.raises(TypeError, match="binary float"):
        canonical_float_hex(MisreportingFloat(1.5))


def test_length_prefixing_and_domains_prevent_hash_ambiguity() -> None:
    assert length_prefixed_hash("trace/v1", [b"ab", b"c"]) != length_prefixed_hash(
        "trace/v1", [b"a", b"bc"]
    )
    assert domain_hash("requirements/v1", b"same") != domain_hash("payload/v1", b"same")


class MisreportingBytes(bytes):
    def __len__(self) -> int:
        return 0


@pytest.mark.parametrize(
    "invalid_chunk",
    (MisreportingBytes(b"real-bytes"), bytearray(b"bytes"), memoryview(b"bytes")),
)
def test_length_prefixed_hash_requires_exact_builtin_bytes(
    invalid_chunk: object,
) -> None:
    with pytest.raises(TypeError, match="chunks must be bytes"):
        length_prefixed_hash("trace/v1", (invalid_chunk,))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "invalid_row",
    (MisreportingBytes(b"real-bytes"), bytearray(b"bytes"), memoryview(b"bytes")),
)
def test_row_stream_hash_requires_exact_builtin_bytes(invalid_row: object) -> None:
    with pytest.raises(TypeError, match="row bytes must be bytes"):
        canonical.row_stream_hash((invalid_row,))  # type: ignore[arg-type]


def test_exact_row_stream_hash_matches_fixed_preimage_vector() -> None:
    rows = (b'{"a":1}', "café".encode())

    assert canonical.ROW_STREAM_HASH_PREFIX == (
        b"nt-v4-validation-row-stream/v1\0"
    )
    assert canonical.row_stream_hash(rows) == (
        "156f55d545591ddb741fb9e17471c1b63260751bdb7a6fedc0f9012b99cd57e7"
    )


def test_exact_row_stream_hash_is_ordered_and_unambiguous() -> None:
    assert canonical.row_stream_hash((b"ab", b"c")) != canonical.row_stream_hash(
        (b"a", b"bc")
    )
    assert canonical.row_stream_hash((b"first", b"second")) != (
        canonical.row_stream_hash((b"second", b"first"))
    )


def test_exact_row_stream_hash_rejects_empty_series_but_accepts_empty_row() -> None:
    with pytest.raises(ValueError, match="at least one row"):
        canonical.row_stream_hash(())
    with pytest.raises(ValueError, match="at least one row"):
        canonical.row_stream_hash(row for row in ())

    assert canonical.row_stream_hash((b"",)) != canonical.row_stream_hash((b"x",))


def test_exact_row_stream_hash_rejects_non_bytes_and_oversized_lengths() -> None:
    with pytest.raises(TypeError, match="row bytes"):
        canonical.row_stream_hash((b"valid", "not-bytes"))  # type: ignore[arg-type]

    class OversizedBytes(bytes):
        def __len__(self) -> int:
            return 1 << 64

    with pytest.raises(TypeError, match="row bytes"):
        canonical.row_stream_hash((OversizedBytes(),))


def test_timestamp_requires_canonical_rfc3339_utc() -> None:
    assert require_canonical_utc_timestamp("2026-12-04T12:30:00Z") == (
        "2026-12-04T12:30:00Z"
    )
    assert require_canonical_utc_timestamp("2026-12-04T12:30:00.123456789Z") == (
        "2026-12-04T12:30:00.123456789Z"
    )
    for value in (
        "2026-12-04 12:30:00Z",
        "2026-12-04T12:30:00+00:00",
        "2026-02-30T12:30:00Z",
        "2026-12-04T12:30:00.120Z",
    ):
        with pytest.raises(CanonicalizationError):
            require_canonical_utc_timestamp(value)
