"""Provider-neutral acquisition coordination over reviewed adapter factories."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import secrets
import stat
import threading
from types import MappingProxyType
import weakref

from .canonical import (
    JSONValue,
    canonical_json_bytes,
    load_json_strict,
    require_sha256,
    validate_json_count,
)
from .contracts import (
    DataRequirements,
    ProviderCapability,
    validate_data_requirements,
)
from .coverage import INHERITED_MINIMUM_FREE_AFTER_BYTES, expected_slot_bounds
from .normalization import ProviderBarCandidate
from .outcomes import ChildOutcome, OutcomeCode, aggregate_outcomes
from .registry import ReviewedRegistry, validate_registry_id
from .window import ResolvedWindow


MAX_CANDIDATE_RECORD_BYTES = 2_040
CANDIDATE_SPOOL_OVERHEAD_BYTES = 4_096
MAX_CANDIDATE_COUNT = 2_000_000


def _freeze_json(value: object) -> JSONValue:
    if value is None or type(value) in (str, int, bool):
        return value
    if type(value) is list or type(value) is tuple:
        return tuple(_freeze_json(item) for item in value)
    if type(value) is dict or isinstance(value, Mapping):
        frozen: dict[str, JSONValue] = {}
        for key, item in value.items():
            if type(key) is not str:
                raise TypeError("provider payload keys must be exact strings")
            frozen[key] = _freeze_json(item)
        return MappingProxyType(frozen)
    raise TypeError(f"unsupported provider payload value: {type(value).__name__}")


@dataclass(frozen=True)
class AcquisitionStoragePolicy:
    generation_root: Path
    acquisition_policy_ref: str
    minimum_free_after_bytes: int

    def __post_init__(self) -> None:
        if not isinstance(self.generation_root, Path):
            raise TypeError("generation_root must be a pathlib Path")
        if not self.generation_root.is_absolute():
            raise ValueError("generation_root must be absolute")
        validate_registry_id(self.acquisition_policy_ref)
        if type(self.minimum_free_after_bytes) is not int:
            raise TypeError("minimum_free_after_bytes must be an exact integer")
        validate_json_count(self.minimum_free_after_bytes)
        if self.minimum_free_after_bytes < INHERITED_MINIMUM_FREE_AFTER_BYTES:
            raise ValueError(
                "minimum_free_after_bytes cannot lower the inherited floor"
            )


def _snapshot_storage_policy(
    policy: AcquisitionStoragePolicy,
) -> AcquisitionStoragePolicy:
    """Reconstruct the policy so frozen-instance mutation cannot cross the boundary."""

    return AcquisitionStoragePolicy(
        generation_root=policy.generation_root,
        acquisition_policy_ref=policy.acquisition_policy_ref,
        minimum_free_after_bytes=policy.minimum_free_after_bytes,
    )


def _snapshot_window(window: ResolvedWindow) -> ResolvedWindow:
    return ResolvedWindow(
        schema_version=window.schema_version,
        mode=window.mode,
        start_utc=window.start_utc,
        end_exclusive_utc=window.end_exclusive_utc,
        start_ns=window.start_ns,
        end_exclusive_ns=window.end_exclusive_ns,
        resolution_time_utc=window.resolution_time_utc,
        resolution_time_ns=window.resolution_time_ns,
        settle_buffer_seconds=window.settle_buffer_seconds,
        settled_through_ns=window.settled_through_ns,
        cutoff_alignment_ns=window.cutoff_alignment_ns,
        lookback=window.lookback,
    )


def _snapshot_candidate(candidate: ProviderBarCandidate) -> ProviderBarCandidate:
    return ProviderBarCandidate(
        data_requirements_id=candidate.data_requirements_id,
        provider_adapter_id=candidate.provider_adapter_id,
        instrument_id=candidate.instrument_id,
        venue=candidate.venue,
        market_type=candidate.market_type,
        bar_interval_ns=candidate.bar_interval_ns,
        source_open_ns=candidate.source_open_ns,
        source_close_inclusive_ns=candidate.source_close_inclusive_ns,
        source_unit_ns=candidate.source_unit_ns,
        open=candidate.open,
        high=candidate.high,
        low=candidate.low,
        close=candidate.close,
        volume=candidate.volume,
        source_artifact_id=candidate.source_artifact_id,
        source_row_number=candidate.source_row_number,
    )


_CANDIDATE_FIELDS = {
    "data_requirements_id",
    "provider_adapter_id",
    "instrument_id",
    "venue",
    "market_type",
    "bar_interval_ns",
    "source_open_ns",
    "source_close_inclusive_ns",
    "source_unit_ns",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "source_artifact_id",
    "source_row_number",
}


def _candidate_document(candidate: ProviderBarCandidate) -> dict[str, object]:
    candidate = _snapshot_candidate(candidate)
    return {
        "data_requirements_id": candidate.data_requirements_id,
        "provider_adapter_id": candidate.provider_adapter_id,
        "instrument_id": candidate.instrument_id,
        "venue": candidate.venue,
        "market_type": candidate.market_type,
        "bar_interval_ns": candidate.bar_interval_ns,
        "source_open_ns": candidate.source_open_ns,
        "source_close_inclusive_ns": candidate.source_close_inclusive_ns,
        "source_unit_ns": candidate.source_unit_ns,
        "open": candidate.open,
        "high": candidate.high,
        "low": candidate.low,
        "close": candidate.close,
        "volume": candidate.volume,
        "source_artifact_id": candidate.source_artifact_id,
        "source_row_number": candidate.source_row_number,
    }


def _candidate_from_bytes(body: bytes) -> ProviderBarCandidate:
    parsed = load_json_strict(body)
    if type(parsed) is not dict or set(parsed) != _CANDIDATE_FIELDS:
        raise ValueError("candidate spool record has an invalid field shape")
    if canonical_json_bytes(parsed) != body:
        raise ValueError("candidate spool record is not canonical JSON")
    return ProviderBarCandidate(**parsed)


def provider_candidate_bytes(candidate: ProviderBarCandidate) -> bytes:
    """Return one exact common candidate as canonical JSON bytes."""

    return canonical_json_bytes(_candidate_document(candidate))


def provider_candidate_from_bytes(body: bytes) -> ProviderBarCandidate:
    """Reconstruct and validate one canonical common candidate record."""

    if type(body) is not bytes:
        raise TypeError("candidate record must be exact bytes")
    return _candidate_from_bytes(body)


def _fsync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _mkdir_chain(root: Path, relative_parts: tuple[str, ...]) -> Path:
    current = root
    if current.is_symlink():
        raise ValueError("staging artifact root cannot be a symlink")
    current.mkdir(mode=0o700, parents=True, exist_ok=True)
    for part in relative_parts:
        if not part or part in {".", ".."} or "/" in part or "\\" in part:
            raise ValueError("unsafe staging artifact path component")
        child = current / part
        try:
            child.mkdir(mode=0o700)
            _fsync_directory(current)
        except FileExistsError:
            pass
        if child.is_symlink() or not child.is_dir():
            raise ValueError("staging artifact path contains a non-directory")
        current = child
    return current


def _validate_relative_parts(parts: tuple[str, ...]) -> None:
    for part in parts:
        if not part or part in {".", ".."} or "/" in part or "\\" in part:
            raise ValueError("unsafe staging artifact path component")


def _open_pinned_root(path: Path) -> tuple[Path, int]:
    """Create/open an absolute directory without following any path symlink."""

    absolute = Path(os.path.abspath(path))
    if not absolute.is_absolute():
        raise ValueError("staging artifact root must be absolute")
    parts = tuple(part for part in absolute.parts if part != absolute.anchor)
    _validate_relative_parts(parts)
    descriptor = os.open(
        absolute.anchor,
        os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
    )
    try:
        for part in parts:
            try:
                child = os.open(
                    part,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=descriptor,
                )
            except FileNotFoundError:
                os.mkdir(part, mode=0o700, dir_fd=descriptor)
                os.fsync(descriptor)
                child = os.open(
                    part,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=descriptor,
                )
            except OSError as exc:
                raise ValueError(
                    "staging artifact root is unsafe or contains a symlink"
                ) from exc
            metadata = os.fstat(child)
            if not stat.S_ISDIR(metadata.st_mode):
                os.close(child)
                raise ValueError("staging artifact root is not a directory")
            os.close(descriptor)
            descriptor = child
    except BaseException:
        os.close(descriptor)
        raise
    return absolute, descriptor


def _close_descriptor(descriptor: int) -> None:
    try:
        os.close(descriptor)
    except OSError:
        pass


class _CandidateStreamLeaseRegistry:
    """Reference counts one candidate spool inode across independent handles."""

    def __init__(self) -> None:
        self._counts: dict[tuple[str, str, int, int], int] = {}
        self._lock = threading.RLock()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Hold the same coordination lock used by acquire and final release."""

        with self._lock:
            yield

    def acquire(
        self,
        key: tuple[str, str, int, int],
        *,
        validate: Callable[[], None] | None = None,
    ) -> None:
        with self._lock:
            if validate is not None:
                validate()
            self._counts[key] = self._counts.get(key, 0) + 1

    def release(
        self,
        key: tuple[str, str, int, int],
        *,
        on_last: Callable[[], None] | None,
    ) -> None:
        with self._lock:
            count = self._counts.get(key)
            if count is None or count <= 0:
                raise RuntimeError("candidate stream lease is not active")
            if count > 1:
                self._counts[key] = count - 1
                return
            try:
                if on_last is not None:
                    on_last()
            finally:
                del self._counts[key]


@dataclass(frozen=True)
class StoredArtifactReference:
    """Immutable content-addressed byte reference beneath one generation root."""

    capability: str
    relative_path: str
    sha256: str
    size_bytes: int
    _store_token: str = field(default="", repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.capability not in {"raw", "rest"}:
            raise ValueError("unsupported staging artifact capability")
        require_sha256(self.sha256, field_name="artifact sha256")
        validate_json_count(self.size_bytes)
        expected = f"{self.capability}/sha256/{self.sha256}"
        if self.relative_path != expected:
            raise ValueError("artifact reference path is not content addressed")
        if type(self._store_token) is not str:
            raise TypeError("artifact store token must be an exact string")


class StagingArtifactStore:
    """Streaming byte store confined to a task-owned generation staging root."""

    def __init__(self, generation_root: Path) -> None:
        if not isinstance(generation_root, Path):
            raise TypeError("generation_root must be a pathlib Path")
        root, descriptor = _open_pinned_root(generation_root)
        self._initialize(root, descriptor)

    @classmethod
    def _from_directory_fd(
        cls,
        generation_root: Path,
        descriptor: int,
    ) -> StagingArtifactStore:
        """Issue a store from an already-held directory capability."""

        if not isinstance(generation_root, Path) or not generation_root.is_absolute():
            raise ValueError("generation_root must be an absolute pathlib Path")
        if type(descriptor) is not int or descriptor < 0:
            raise ValueError("staging artifact store descriptor is invalid")
        metadata = os.fstat(descriptor)
        if not stat.S_ISDIR(metadata.st_mode):
            raise ValueError("staging artifact store capability is not a directory")
        instance = cls.__new__(cls)
        instance._initialize(Path(os.path.abspath(generation_root)), descriptor)
        return instance

    def _initialize(self, root: Path, descriptor: int) -> None:
        self._root = root
        self._root_fd = descriptor
        metadata = os.fstat(descriptor)
        self._root_identity = (metadata.st_dev, metadata.st_ino)
        self._store_token = secrets.token_hex(32)
        self._issued_references: dict[int, StoredArtifactReference] = {}
        self._issued_candidate_streams: weakref.WeakValueDictionary[
            int, ProviderCandidateStream
        ] = weakref.WeakValueDictionary()
        self._candidate_stream_leases = _CandidateStreamLeaseRegistry()
        self._finalizer = weakref.finalize(self, _close_descriptor, descriptor)

    @property
    def root(self) -> Path:
        return self._root

    def _issue(
        self,
        reference: StoredArtifactReference,
    ) -> StoredArtifactReference:
        self._issued_references[id(reference)] = reference
        return reference

    def owns_reference(self, reference: StoredArtifactReference) -> bool:
        """Return whether this exact opaque reference was issued by this store."""

        return (
            type(reference) is StoredArtifactReference
            and self._issued_references.get(id(reference)) is reference
            and reference._store_token == self._store_token
        )

    def _issue_candidate_stream(
        self,
        stream: ProviderCandidateStream,
    ) -> ProviderCandidateStream:
        self._issued_candidate_streams[id(stream)] = stream
        return stream

    def owns_candidate_stream(self, stream: ProviderCandidateStream) -> bool:
        """Return whether this exact stream was issued from the pinned root."""

        return (
            type(stream) is ProviderCandidateStream
            and self._issued_candidate_streams.get(id(stream)) is stream
            and stream._store_token == self._store_token
        )

    def _require_open(self) -> int:
        descriptor = getattr(self, "_root_fd", -1)
        if descriptor < 0:
            raise RuntimeError("staging artifact store is closed")
        metadata = os.fstat(descriptor)
        if (metadata.st_dev, metadata.st_ino) != self._root_identity:
            raise ValueError("staging artifact root capability changed")
        return descriptor

    def _open_directory(
        self,
        parts: tuple[str, ...],
        *,
        create: bool,
    ) -> int:
        _validate_relative_parts(parts)
        descriptor = os.dup(self._require_open())
        try:
            for part in parts:
                try:
                    child = os.open(
                        part,
                        os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                        dir_fd=descriptor,
                    )
                except FileNotFoundError:
                    if not create:
                        raise
                    os.mkdir(part, mode=0o700, dir_fd=descriptor)
                    os.fsync(descriptor)
                    child = os.open(
                        part,
                        os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                        dir_fd=descriptor,
                    )
                os.close(descriptor)
                descriptor = child
        except BaseException as exc:
            os.close(descriptor)
            if isinstance(exc, (FileNotFoundError, ValueError, RuntimeError)):
                raise
            raise ValueError(
                "staging artifact path is unsafe, symlinked, or unconfined"
            ) from exc
        return descriptor

    def _open_working_directory(self, name: str) -> tuple[int, int]:
        """Return pinned working/child descriptors owned by this store."""

        _validate_relative_parts((name,))
        working_fd = self._open_directory(("working",), create=True)
        try:
            child_fd = _open_or_create_directory_at(working_fd, name)
        except BaseException:
            os.close(working_fd)
            raise
        return working_fd, child_fd

    def free_bytes(self) -> int:
        """Measure free bytes on the filesystem behind the pinned root fd."""

        values = os.fstatvfs(self._require_open())
        free = values.f_bavail * values.f_frsize
        validate_json_count(free)
        return free

    def capability_path(self) -> Path:
        """Return a process-local path bound to the held root descriptor."""

        return Path(f"/proc/self/fd/{self._require_open()}")

    def close(self) -> None:
        descriptor = getattr(self, "_root_fd", -1)
        if descriptor < 0:
            return
        self._root_fd = -1
        self._finalizer.detach()
        os.close(descriptor)

    def revoke(self) -> None:
        """Irreversibly revoke this store and every live issued spool handle."""

        for stream in list(self._issued_candidate_streams.values()):
            stream.close()
        self.close()

    def __enter__(self) -> StagingArtifactStore:
        self._require_open()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def put_stream(
        self,
        *,
        capability: str,
        chunks: Iterable[bytes],
        expected_sha256: str | None = None,
    ) -> StoredArtifactReference:
        if capability not in {"raw", "rest"}:
            raise ValueError("unsupported staging artifact capability")
        if expected_sha256 is not None:
            require_sha256(expected_sha256, field_name="expected_sha256")
        if isinstance(chunks, (str, bytes, bytearray)) or not isinstance(
            chunks, Iterable
        ):
            raise TypeError("chunks must be an iterable of exact bytes")
        temporary_parent_fd = self._open_directory((capability, "tmp"), create=True)
        temporary_name = f"part-{secrets.token_hex(16)}"
        descriptor = os.open(
            temporary_name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
            dir_fd=temporary_parent_fd,
        )
        digest = hashlib.sha256()
        size = 0
        try:
            for chunk in chunks:
                if type(chunk) is not bytes:
                    raise TypeError("artifact chunks must be exact bytes")
                view = memoryview(chunk)
                while view:
                    written = os.write(descriptor, view)
                    if written <= 0:
                        raise OSError("short artifact write")
                    view = view[written:]
                digest.update(chunk)
                size += len(chunk)
                validate_json_count(size)
            os.fsync(descriptor)
        except BaseException:
            os.close(descriptor)
            try:
                os.unlink(temporary_name, dir_fd=temporary_parent_fd)
            except FileNotFoundError:
                pass
            os.close(temporary_parent_fd)
            raise
        else:
            os.close(descriptor)
        actual_sha256 = digest.hexdigest()
        if expected_sha256 is not None and actual_sha256 != expected_sha256:
            os.unlink(temporary_name, dir_fd=temporary_parent_fd)
            os.close(temporary_parent_fd)
            raise ValueError("staged artifact digest does not match expectation")
        final_parent_fd = self._open_directory((capability, "sha256"), create=True)
        try:
            os.link(
                temporary_name,
                actual_sha256,
                src_dir_fd=temporary_parent_fd,
                dst_dir_fd=final_parent_fd,
                follow_symlinks=False,
            )
        except FileExistsError:
            try:
                existing = self.resume_verified(
                    capability=capability,
                    expected_sha256=actual_sha256,
                    expected_size_bytes=size,
                )
            finally:
                os.unlink(temporary_name, dir_fd=temporary_parent_fd)
                os.close(temporary_parent_fd)
                os.close(final_parent_fd)
            return existing
        os.unlink(temporary_name, dir_fd=temporary_parent_fd)
        os.fsync(temporary_parent_fd)
        os.fsync(final_parent_fd)
        os.close(temporary_parent_fd)
        os.close(final_parent_fd)
        try:
            capability_fd = self._open_directory((capability,), create=False)
            try:
                os.rmdir("tmp", dir_fd=capability_fd)
                os.fsync(capability_fd)
            finally:
                os.close(capability_fd)
        except OSError:
            pass
        return self._issue(
            StoredArtifactReference(
                capability=capability,
                relative_path=f"{capability}/sha256/{actual_sha256}",
                sha256=actual_sha256,
                size_bytes=size,
                _store_token=self._store_token,
            )
        )

    def _validated_reference(
        self, reference: StoredArtifactReference
    ) -> StoredArtifactReference:
        if type(reference) is not StoredArtifactReference:
            raise TypeError("reference must be an exact StoredArtifactReference")
        reconstructed = StoredArtifactReference(
            capability=reference.capability,
            relative_path=reference.relative_path,
            sha256=reference.sha256,
            size_bytes=reference.size_bytes,
            _store_token=reference._store_token,
        )
        if reconstructed._store_token != self._store_token:
            raise ValueError("staged artifact belongs to a foreign store capability")
        return reconstructed

    def _open_reference(self, reference: StoredArtifactReference) -> int:
        reconstructed = self._validated_reference(reference)
        parent_fd = self._open_directory(
            (reconstructed.capability, "sha256"), create=False
        )
        try:
            descriptor = os.open(
                reconstructed.sha256,
                os.O_RDONLY | os.O_NOFOLLOW,
                dir_fd=parent_fd,
            )
        except OSError as exc:
            raise ValueError(
                "staging artifact path is unsafe, symlinked, or unconfined"
            ) from exc
        finally:
            os.close(parent_fd)
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            os.close(descriptor)
            raise ValueError("staged artifact is not a regular confined file")
        return descriptor

    def iter_chunks(
        self,
        reference: StoredArtifactReference,
        *,
        chunk_size: int = 64 * 1024,
    ) -> Iterator[bytes]:
        if type(chunk_size) is not int or chunk_size <= 0:
            raise ValueError("chunk_size must be a positive exact integer")
        reconstructed = self._validated_reference(reference)
        descriptor = self._open_reference(reconstructed)
        digest = hashlib.sha256()
        size = 0
        try:
            while True:
                chunk = os.read(descriptor, chunk_size)
                if not chunk:
                    break
                digest.update(chunk)
                size += len(chunk)
                yield chunk
        finally:
            os.close(descriptor)
        if (
            size != reconstructed.size_bytes
            or digest.hexdigest() != reconstructed.sha256
        ):
            raise ValueError("staged artifact failed streaming integrity validation")

    def resume_verified(
        self,
        *,
        capability: str,
        expected_sha256: str,
        expected_size_bytes: int,
    ) -> StoredArtifactReference:
        reference = StoredArtifactReference(
            capability=capability,
            relative_path=f"{capability}/sha256/{expected_sha256}",
            sha256=expected_sha256,
            size_bytes=expected_size_bytes,
            _store_token=self._store_token,
        )
        try:
            for _ in self.iter_chunks(reference):
                pass
        except (FileNotFoundError, OSError, ValueError) as exc:
            raise ValueError("staged artifact resume digest or size mismatch") from exc
        return self._issue(reference)

    def resume_verified_digest(
        self,
        *,
        capability: str,
        expected_sha256: str,
    ) -> StoredArtifactReference:
        """Resume a content-addressed part when its exact size is not pre-known."""

        require_sha256(expected_sha256, field_name="expected_sha256")
        candidate = StoredArtifactReference(
            capability=capability,
            relative_path=f"{capability}/sha256/{expected_sha256}",
            sha256=expected_sha256,
            size_bytes=0,
            _store_token=self._store_token,
        )
        try:
            descriptor = self._open_reference(candidate)
            metadata = os.fstat(descriptor)
            os.close(descriptor)
        except (OSError, ValueError) as exc:
            raise ValueError("staged artifact resume target is unavailable") from exc
        return self.resume_verified(
            capability=capability,
            expected_sha256=expected_sha256,
            expected_size_bytes=metadata.st_size,
        )


def _open_or_create_directory_at(parent_fd: int, name: str) -> int:
    _validate_relative_parts((name,))
    try:
        descriptor = os.open(
            name,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
            dir_fd=parent_fd,
        )
    except FileNotFoundError:
        os.mkdir(name, mode=0o700, dir_fd=parent_fd)
        os.fsync(parent_fd)
        descriptor = os.open(
            name,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
            dir_fd=parent_fd,
        )
    metadata = os.fstat(descriptor)
    if not stat.S_ISDIR(metadata.st_mode):
        os.close(descriptor)
        raise ValueError("candidate spool path contains a non-directory")
    return descriptor


def _close_descriptors(descriptors: tuple[int, ...]) -> None:
    for descriptor in descriptors:
        _close_descriptor(descriptor)


def _child_matches_descriptor(parent_fd: int, name: str, child_fd: int) -> bool:
    try:
        actual = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        expected = os.fstat(child_fd)
    except OSError:
        return False
    return (actual.st_dev, actual.st_ino) == (expected.st_dev, expected.st_ino)


def _release_candidate_stream(
    registry: _CandidateStreamLeaseRegistry,
    lease_key: tuple[str, str, int, int],
    sha256: str,
    file_identity: tuple[int, int],
    descriptors: tuple[int, int, int, int],
) -> None:
    root_fd, working_fd, streams_fd, digest_fd = descriptors

    def remove_last_spool() -> None:
        try:
            metadata = os.stat(
                sha256,
                dir_fd=digest_fd,
                follow_symlinks=False,
            )
        except FileNotFoundError:
            metadata = None
        if metadata is not None and (metadata.st_dev, metadata.st_ino) == file_identity:
            os.unlink(sha256, dir_fd=digest_fd)
            os.fsync(digest_fd)
        if _child_matches_descriptor(streams_fd, "sha256", digest_fd):
            try:
                os.rmdir("sha256", dir_fd=streams_fd)
                os.fsync(streams_fd)
            except OSError:
                pass
        if _child_matches_descriptor(working_fd, "candidate-streams", streams_fd):
            try:
                os.rmdir("candidate-streams", dir_fd=working_fd)
                os.fsync(working_fd)
            except OSError:
                pass
        if _child_matches_descriptor(root_fd, "working", working_fd):
            try:
                os.rmdir("working", dir_fd=root_fd)
                os.fsync(root_fd)
            except OSError:
                pass

    try:
        registry.release(lease_key, on_last=remove_last_spool)
    finally:
        _close_descriptors((digest_fd, streams_fd, working_fd, root_fd))


@dataclass(frozen=True, eq=False)
class ProviderCandidateStream:
    """Replayable uint64-framed candidate stream stored under the generation."""

    spool_path: Path
    sha256: str
    count: int
    _root_fd: int = field(repr=False, compare=False)
    _working_fd: int = field(repr=False, compare=False)
    _streams_fd: int = field(repr=False, compare=False)
    _digest_fd: int = field(repr=False, compare=False)
    _file_identity: tuple[int, int] = field(repr=False, compare=False)
    _store_token: str = field(repr=False, compare=False)
    _lease_registry: _CandidateStreamLeaseRegistry = field(
        repr=False,
        compare=False,
    )
    _lease_key: tuple[str, str, int, int] = field(repr=False, compare=False)
    _closed: bool = field(default=False, init=False, repr=False, compare=False)
    _finalizer: object = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not isinstance(self.spool_path, Path) or not self.spool_path.is_absolute():
            raise ValueError("candidate spool_path must be an absolute pathlib Path")
        require_sha256(self.sha256, field_name="candidate stream sha256")
        validate_json_count(self.count)
        descriptors = (
            self._root_fd,
            self._working_fd,
            self._streams_fd,
            self._digest_fd,
        )
        if any(
            type(descriptor) is not int or descriptor < 0 for descriptor in descriptors
        ):
            raise ValueError("candidate stream requires pinned directory descriptors")
        if (
            type(self._file_identity) is not tuple
            or len(self._file_identity) != 2
            or any(type(value) is not int for value in self._file_identity)
        ):
            raise ValueError("candidate stream file identity is invalid")
        if type(self._store_token) is not str or not self._store_token:
            raise ValueError("candidate stream store capability is invalid")
        if type(self._lease_registry) is not _CandidateStreamLeaseRegistry:
            raise TypeError("candidate stream lease registry is invalid")
        if (
            type(self._lease_key) is not tuple
            or len(self._lease_key) != 4
            or self._lease_key
            != (
                self._store_token,
                self.sha256,
                self._file_identity[0],
                self._file_identity[1],
            )
        ):
            raise ValueError("candidate stream lease identity is invalid")
        object.__setattr__(
            self,
            "_finalizer",
            weakref.finalize(
                self,
                _release_candidate_stream,
                self._lease_registry,
                self._lease_key,
                self.sha256,
                self._file_identity,
                descriptors,
            ),
        )

    @classmethod
    def create(
        cls,
        artifact_store: StagingArtifactStore,
        candidates: Iterable[ProviderBarCandidate],
        *,
        maximum_count: int | None = None,
    ) -> ProviderCandidateStream:
        if type(artifact_store) is not StagingArtifactStore:
            raise TypeError(
                "candidate stream requires an exact staging artifact store capability"
            )
        if isinstance(candidates, (str, bytes, bytearray)) or not isinstance(
            candidates, Iterable
        ):
            raise TypeError("candidates must be an iterable")
        selected_maximum = (
            MAX_CANDIDATE_COUNT if maximum_count is None else maximum_count
        )
        if type(selected_maximum) is not int or selected_maximum <= 0:
            raise ValueError("candidate maximum_count must be a positive integer")
        validate_json_count(selected_maximum)
        root_fd = os.dup(artifact_store._require_open())
        working_fd = streams_fd = temporary_parent_fd = digest_fd = None
        temporary_name = f"candidates-{secrets.token_hex(16)}"
        created_final = False
        temporary_identity: tuple[int, int] | None = None
        lease_key: tuple[str, str, int, int] | None = None
        lease_acquired = False
        digest = hashlib.sha256()
        count = 0
        try:
            working_fd = _open_or_create_directory_at(root_fd, "working")
            streams_fd = _open_or_create_directory_at(
                working_fd,
                "candidate-streams",
            )
            temporary_parent_fd = _open_or_create_directory_at(streams_fd, "tmp")
            descriptor = os.open(
                temporary_name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
                dir_fd=temporary_parent_fd,
            )
            try:
                metadata = os.fstat(descriptor)
                temporary_identity = (metadata.st_dev, metadata.st_ino)
                for candidate in candidates:
                    if count >= selected_maximum:
                        raise ValueError(
                            "candidate aggregate count exceeds its maximum"
                        )
                    record = canonical_json_bytes(_candidate_document(candidate))
                    if len(record) > MAX_CANDIDATE_RECORD_BYTES:
                        raise ValueError("candidate record size exceeds its maximum")
                    frame = len(record).to_bytes(8, "big") + record
                    view = memoryview(frame)
                    while view:
                        written = os.write(descriptor, view)
                        if written <= 0:
                            raise OSError("short candidate spool write")
                        view = view[written:]
                    digest.update(frame)
                    count += 1
                    validate_json_count(count)
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            stream_sha256 = digest.hexdigest()
            digest_fd = _open_or_create_directory_at(streams_fd, "sha256")
            try:
                os.link(
                    temporary_name,
                    stream_sha256,
                    src_dir_fd=temporary_parent_fd,
                    dst_dir_fd=digest_fd,
                    follow_symlinks=False,
                )
                created_final = True
            except FileExistsError:
                pass
            os.unlink(temporary_name, dir_fd=temporary_parent_fd)
            os.fsync(temporary_parent_fd)
            os.fsync(digest_fd)
            try:
                os.rmdir("tmp", dir_fd=streams_fd)
                os.fsync(streams_fd)
            except OSError:
                pass
            with artifact_store._candidate_stream_leases.transaction():
                final_descriptor = os.open(
                    stream_sha256,
                    os.O_RDONLY | os.O_NOFOLLOW,
                    dir_fd=digest_fd,
                )
                try:
                    final_metadata = os.fstat(final_descriptor)
                    if not stat.S_ISREG(final_metadata.st_mode):
                        raise ValueError("candidate spool is not a regular file")
                    file_identity = (final_metadata.st_dev, final_metadata.st_ino)
                    lease_key = (
                        artifact_store._store_token,
                        stream_sha256,
                        file_identity[0],
                        file_identity[1],
                    )

                    def validate_existing() -> None:
                        metadata = os.fstat(final_descriptor)
                        if (
                            not stat.S_ISREG(metadata.st_mode)
                            or (metadata.st_dev, metadata.st_ino) != file_identity
                        ):
                            raise ValueError("candidate spool inode capability changed")
                        os.lseek(final_descriptor, 0, os.SEEK_SET)
                        observed_digest = hashlib.sha256()
                        observed_count = 0
                        while True:
                            prefix = os.read(final_descriptor, 8)
                            if not prefix:
                                break
                            if len(prefix) != 8:
                                raise ValueError(
                                    "candidate spool has a truncated length prefix"
                                )
                            size = int.from_bytes(prefix, "big")
                            if size <= 0 or size > MAX_CANDIDATE_RECORD_BYTES:
                                raise ValueError(
                                    "candidate spool frame length is invalid"
                                )
                            chunks: list[bytes] = []
                            remaining = size
                            while remaining:
                                chunk = os.read(
                                    final_descriptor,
                                    min(remaining, 64 * 1024),
                                )
                                if not chunk:
                                    raise ValueError(
                                        "candidate spool has a truncated frame"
                                    )
                                chunks.append(chunk)
                                remaining -= len(chunk)
                            body = b"".join(chunks)
                            _candidate_from_bytes(body)
                            observed_digest.update(prefix)
                            observed_digest.update(body)
                            observed_count += 1
                        if (
                            observed_count != count
                            or observed_digest.hexdigest() != stream_sha256
                        ):
                            raise ValueError(
                                "existing candidate spool failed digest validation"
                            )

                    artifact_store._candidate_stream_leases.acquire(
                        lease_key,
                        validate=None if created_final else validate_existing,
                    )
                    lease_acquired = True
                finally:
                    os.close(final_descriptor)
            stream = cls(
                artifact_store.root
                / "working"
                / "candidate-streams"
                / "sha256"
                / stream_sha256,
                stream_sha256,
                count,
                root_fd,
                working_fd,
                streams_fd,
                digest_fd,
                file_identity,
                artifact_store._store_token,
                artifact_store._candidate_stream_leases,
                lease_key,
            )
            lease_acquired = False
            root_fd = working_fd = streams_fd = digest_fd = None
            return artifact_store._issue_candidate_stream(stream)
        except BaseException:
            if lease_acquired and lease_key is not None:
                artifact_store._candidate_stream_leases.release(
                    lease_key,
                    on_last=None,
                )
            if temporary_parent_fd is not None:
                try:
                    os.unlink(temporary_name, dir_fd=temporary_parent_fd)
                except FileNotFoundError:
                    pass
            if (
                created_final
                and digest_fd is not None
                and temporary_identity is not None
            ):
                try:
                    final_metadata = os.stat(
                        digest.hexdigest(),
                        dir_fd=digest_fd,
                        follow_symlinks=False,
                    )
                    if (final_metadata.st_dev, final_metadata.st_ino) == (
                        temporary_identity
                    ):
                        os.unlink(digest.hexdigest(), dir_fd=digest_fd)
                        os.fsync(digest_fd)
                except FileNotFoundError:
                    pass
            raise
        finally:
            for descriptor in (
                temporary_parent_fd,
                digest_fd,
                streams_fd,
                working_fd,
                root_fd,
            ):
                if descriptor is not None:
                    _close_descriptor(descriptor)

    def __iter__(self) -> Iterator[ProviderBarCandidate]:
        if self._closed:
            raise RuntimeError("candidate stream is closed and cleaned")
        descriptor = os.open(
            self.sha256,
            os.O_RDONLY | os.O_NOFOLLOW,
            dir_fd=self._digest_fd,
        )
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or (metadata.st_dev, metadata.st_ino) != self._file_identity
        ):
            os.close(descriptor)
            raise ValueError("candidate spool inode capability changed")
        digest = hashlib.sha256()
        count = 0

        def read_exact(size: int) -> bytes:
            chunks: list[bytes] = []
            remaining = size
            while remaining:
                chunk = os.read(descriptor, min(remaining, 64 * 1024))
                if not chunk:
                    raise ValueError("candidate spool has a truncated frame")
                chunks.append(chunk)
                remaining -= len(chunk)
            return b"".join(chunks)

        try:
            while True:
                prefix = os.read(descriptor, 8)
                if not prefix:
                    break
                if len(prefix) != 8:
                    raise ValueError("candidate spool has a truncated length prefix")
                size = int.from_bytes(prefix, "big")
                if size <= 0 or size > MAX_CANDIDATE_RECORD_BYTES:
                    raise ValueError("candidate spool frame length is invalid")
                body = read_exact(size)
                digest.update(prefix)
                digest.update(body)
                count += 1
                yield _candidate_from_bytes(body)
        finally:
            os.close(descriptor)
        if count != self.count or digest.hexdigest() != self.sha256:
            raise ValueError("candidate spool digest or record count mismatch")

    def __len__(self) -> int:
        return self.count

    def close(self) -> None:
        if self._closed:
            return
        object.__setattr__(self, "_closed", True)
        finalizer = self._finalizer
        if not isinstance(finalizer, weakref.finalize):
            raise AssertionError("candidate stream lost its cleanup finalizer")
        finalizer()

    def _release_capability_only(self) -> None:
        if self._closed:
            return
        object.__setattr__(self, "_closed", True)
        finalizer = self._finalizer
        if isinstance(finalizer, weakref.finalize):
            finalizer.detach()
        try:
            self._lease_registry.release(self._lease_key, on_last=None)
        finally:
            _close_descriptors(
                (
                    self._digest_fd,
                    self._streams_fd,
                    self._working_fd,
                    self._root_fd,
                )
            )

    def __enter__(self) -> ProviderCandidateStream:
        if self._closed:
            raise RuntimeError("candidate stream is closed and cleaned")
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def __getitem__(self, index: int) -> ProviderBarCandidate:
        if type(index) is not int:
            raise TypeError("candidate stream indices must be exact integers")
        normalized = index if index >= 0 else self.count + index
        if not 0 <= normalized < self.count:
            raise IndexError("candidate stream index out of range")
        for current, candidate in enumerate(self):
            if current == normalized:
                return candidate
        raise ValueError("candidate stream ended before its bound count")

    def __eq__(self, other: object) -> bool:
        if type(other) is ProviderCandidateStream:
            return (
                self.sha256 == other.sha256
                and self.count == other.count
                and tuple(self) == tuple(other)
            )
        if type(other) is tuple:
            if len(other) != self.count:
                return False
            return all(left == right for left, right in zip(self, other, strict=True))
        return NotImplemented


@dataclass(frozen=True)
class ProviderSelectorView:
    instrument_key: str
    roles: tuple[str, ...]
    selector_schema_version: str
    selector_payload_sha256: str
    selector_payload: Mapping[str, JSONValue]

    def __post_init__(self) -> None:
        if type(self.instrument_key) is not str or not self.instrument_key:
            raise ValueError("instrument_key must be a nonempty exact string")
        if type(self.roles) is not tuple or not self.roles:
            raise TypeError("roles must be a nonempty exact tuple")
        if any(type(role) is not str or not role for role in self.roles):
            raise TypeError("roles must contain exact nonempty strings")
        if type(self.selector_schema_version) is not str:
            raise TypeError("selector_schema_version must be an exact string")
        require_sha256(
            self.selector_payload_sha256,
            field_name="selector_payload_sha256",
        )
        frozen = _freeze_json(self.selector_payload)
        if not isinstance(frozen, Mapping):
            raise TypeError("selector_payload must be an object")
        object.__setattr__(self, "selector_payload", frozen)


@dataclass(frozen=True)
class ProviderStreamView:
    stream_id: str
    instrument_key: str
    data_kind: str
    duration_ns: str
    price_type: str
    aggregation_type: str
    required_provider_capability_id: str


@dataclass(frozen=True)
class ProviderPlanningRequest:
    data_requirements_id: str
    source_binding_id: str
    provider_adapter_id: str
    provider_capability_id: str
    venue: str
    market_type: str
    instrument_selectors: tuple[ProviderSelectorView, ...]
    streams: tuple[ProviderStreamView, ...]
    required_metadata_field_ids: tuple[str, ...]
    window: ResolvedWindow
    acquisition_policy_ref: str

    def __post_init__(self) -> None:
        require_sha256(
            self.data_requirements_id,
            field_name="data_requirements_id",
        )
        validate_registry_id(self.provider_adapter_id)
        validate_registry_id(self.provider_capability_id)
        validate_registry_id(self.acquisition_policy_ref)
        if type(self.instrument_selectors) is not tuple:
            raise TypeError("instrument_selectors must be an exact tuple")
        if type(self.streams) is not tuple:
            raise TypeError("streams must be an exact tuple")
        if type(self.required_metadata_field_ids) is not tuple:
            raise TypeError("required_metadata_field_ids must be an exact tuple")
        if type(self.window) is not ResolvedWindow:
            raise TypeError("window must be an exact ResolvedWindow")


@dataclass(frozen=True)
class ProviderFetchResult:
    candidates: tuple[ProviderBarCandidate, ...] | ProviderCandidateStream
    artifacts: tuple[object, ...]
    child_outcomes: tuple[ChildOutcome | OutcomeCode, ...]

    def __post_init__(self) -> None:
        if type(self.candidates) is tuple:
            if any(type(item) is not ProviderBarCandidate for item in self.candidates):
                raise TypeError(
                    "candidates must contain exact ProviderBarCandidate values"
                )
        elif type(self.candidates) is not ProviderCandidateStream:
            raise TypeError("candidates must be an exact tuple or candidate stream")
        if type(self.artifacts) is not tuple:
            raise TypeError("artifacts must be an exact tuple")
        if type(self.child_outcomes) is not tuple:
            raise TypeError("child_outcomes must be an exact tuple")
        for child in self.child_outcomes:
            if type(child) not in (ChildOutcome, OutcomeCode):
                raise TypeError("child_outcomes contain an unsupported value")


@dataclass(frozen=True)
class AcquisitionResult:
    outcome: OutcomeCode
    provider_plan: object
    candidates: ProviderCandidateStream
    artifacts: tuple[object, ...]
    child_outcomes: tuple[ChildOutcome | OutcomeCode, ...]

    def __post_init__(self) -> None:
        if type(self.outcome) is not OutcomeCode:
            raise TypeError("outcome must be an exact OutcomeCode")
        if type(self.candidates) is not ProviderCandidateStream:
            raise TypeError("candidates must be an exact ProviderCandidateStream")


def _provider_request(
    requirements: DataRequirements,
    window: ResolvedWindow,
    storage_policy: AcquisitionStoragePolicy,
) -> ProviderPlanningRequest:
    return ProviderPlanningRequest(
        data_requirements_id=requirements.requirements_id,
        source_binding_id=requirements.source_binding_id,
        provider_adapter_id=requirements.provider_adapter_id,
        provider_capability_id=requirements.provider_capability_id,
        venue=requirements.venue,
        market_type=requirements.market_type.value,
        instrument_selectors=tuple(
            ProviderSelectorView(
                instrument_key=item.instrument_key,
                roles=tuple(role.value for role in item.roles),
                selector_schema_version=item.selector_schema_version,
                selector_payload_sha256=item.selector_payload_sha256,
                selector_payload=item.selector_payload,
            )
            for item in requirements.instrument_selectors
        ),
        streams=tuple(
            ProviderStreamView(
                stream_id=item.stream_id,
                instrument_key=item.instrument_key,
                data_kind=item.data_kind.value,
                duration_ns=item.duration_ns,
                price_type=item.price_type,
                aggregation_type=item.aggregation_type,
                required_provider_capability_id=(item.required_provider_capability_id),
            )
            for item in requirements.streams
        ),
        required_metadata_field_ids=requirements.required_metadata_field_ids,
        window=window,
        acquisition_policy_ref=storage_policy.acquisition_policy_ref,
    )


def coordinate_acquisition(
    requirements: DataRequirements,
    window: ResolvedWindow,
    storage_policy: AcquisitionStoragePolicy,
    provider_id: str,
    provider_registry: ReviewedRegistry[object],
    *,
    artifact_store: StagingArtifactStore,
) -> AcquisitionResult:
    """Plan and fetch through one explicit reviewed provider registration."""

    if type(requirements) is not DataRequirements:
        raise TypeError("requirements must be an exact DataRequirements")
    if type(window) is not ResolvedWindow:
        raise TypeError("window must be an exact ResolvedWindow")
    if type(storage_policy) is not AcquisitionStoragePolicy:
        raise TypeError("storage_policy must be an exact AcquisitionStoragePolicy")
    validate_registry_id(provider_id)
    if type(provider_registry) is not ReviewedRegistry:
        raise TypeError("provider_registry must be an exact ReviewedRegistry")
    if type(artifact_store) is not StagingArtifactStore:
        raise TypeError("artifact_store must be an exact StagingArtifactStore")

    # Every authority-bearing object is reconstructed before any provider code
    # runs.  This deliberately catches object.__setattr__ mutations of frozen
    # dataclasses, including selector payload/hash pairs.
    requirements_snapshot = DataRequirements.from_dict(requirements.to_dict())
    window_snapshot = _snapshot_window(window)
    storage_snapshot = _snapshot_storage_policy(storage_policy)
    if Path(os.path.abspath(storage_snapshot.generation_root)) != artifact_store.root:
        raise ValueError("artifact store and storage generation root disagree")
    artifact_store._require_open()
    if provider_id != requirements_snapshot.provider_adapter_id:
        raise ValueError("selected provider adapter mismatch")

    provider = provider_registry.create(provider_id)
    adapter_id = getattr(provider, "adapter_id", None)
    capability = getattr(provider, "capability", None)
    if type(adapter_id) is not str or adapter_id != provider_id:
        raise ValueError("registered provider adapter identity mismatch")
    if type(capability) is not ProviderCapability:
        raise TypeError("registered provider capability must be exact")
    capability_snapshot = ProviderCapability.from_dict(capability.to_dict())
    validate_data_requirements(requirements_snapshot, capability_snapshot)
    planner = getattr(provider, "plan", None)
    fetcher = getattr(provider, "fetch", None)
    if not callable(planner) or not callable(fetcher):
        raise TypeError("registered provider must implement plan and fetch")

    request = _provider_request(
        requirements_snapshot,
        window_snapshot,
        storage_snapshot,
    )
    provider_plan = planner(request)
    fetched = fetcher(provider_plan, storage_snapshot, artifact_store)
    if type(fetched) is not ProviderFetchResult:
        raise TypeError("provider fetch must return an exact ProviderFetchResult")
    expected_streams = {item.stream_id: item for item in requirements_snapshot.streams}
    outcomes: list[ChildOutcome] = []
    seen_outcomes: set[str] = set()
    for child in fetched.child_outcomes:
        if type(child) is not ChildOutcome:
            raise ValueError("each requested stream requires one named child outcome")
        snapshot = ChildOutcome(
            name=child.name,
            outcome=child.outcome,
            required=child.required,
            succeeded=child.succeeded,
        )
        if snapshot.name not in expected_streams:
            raise ValueError(f"unknown stream outcome: {snapshot.name}")
        if snapshot.name in seen_outcomes:
            raise ValueError(f"duplicate stream outcome: {snapshot.name}")
        if not snapshot.required:
            raise ValueError("requested stream outcome must be terminal and required")
        seen_outcomes.add(snapshot.name)
        outcomes.append(snapshot)
    missing = set(expected_streams) - seen_outcomes
    if missing:
        raise ValueError(f"missing stream outcomes: {sorted(missing)}")

    allowed_durations = {
        item.duration_ns
        for item in requirements_snapshot.streams
        if item.data_kind.value == "bar"
    }
    window_start = int(window_snapshot.start_ns)
    window_end = int(window_snapshot.end_exclusive_ns)

    def validated_candidates() -> Iterator[ProviderBarCandidate]:
        for item in fetched.candidates:
            candidate = _snapshot_candidate(item)
            if candidate.data_requirements_id != requirements_snapshot.requirements_id:
                raise ValueError("provider candidate requirements identity mismatch")
            if candidate.provider_adapter_id != provider_id:
                raise ValueError("provider candidate adapter identity mismatch")
            if candidate.venue != requirements_snapshot.venue:
                raise ValueError("provider candidate venue mismatch")
            if candidate.market_type != requirements_snapshot.market_type.value:
                raise ValueError("provider candidate market type mismatch")
            if candidate.bar_interval_ns not in allowed_durations:
                raise ValueError("provider candidate stream duration mismatch")
            candidate_open = int(candidate.source_open_ns)
            candidate_end = candidate_open + int(candidate.bar_interval_ns)
            if candidate_open < window_start or candidate_end > window_end:
                raise ValueError("provider candidate lies outside the requested window")
            yield candidate

    if type(fetched.candidates) is ProviderCandidateStream:
        if not artifact_store.owns_candidate_stream(fetched.candidates):
            raise ValueError(
                "provider candidate stream belongs to a foreign staging capability"
            )
        for _ in validated_candidates():
            pass
        candidates = fetched.candidates
    else:
        candidates = ProviderCandidateStream.create(
            artifact_store,
            validated_candidates(),
            maximum_count=max(
                1,
                sum(
                    expected_slot_bounds(
                        start_ns=window_snapshot.start_ns,
                        end_exclusive_ns=window_snapshot.end_exclusive_ns,
                        duration_ns=stream.duration_ns,
                    ).count
                    for stream in requirements_snapshot.streams
                ),
            ),
        )
    child_outcomes = tuple(outcomes)
    outcome = aggregate_outcomes(child_outcomes)
    return AcquisitionResult(
        outcome=outcome,
        provider_plan=provider_plan,
        candidates=candidates,
        artifacts=fetched.artifacts,
        child_outcomes=child_outcomes,
    )


__all__ = [
    "AcquisitionResult",
    "AcquisitionStoragePolicy",
    "ProviderCandidateStream",
    "ProviderFetchResult",
    "ProviderPlanningRequest",
    "ProviderSelectorView",
    "ProviderStreamView",
    "StagingArtifactStore",
    "StoredArtifactReference",
    "coordinate_acquisition",
    "provider_candidate_bytes",
    "provider_candidate_from_bytes",
]
