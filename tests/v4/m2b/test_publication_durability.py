"""DATA-01: distinguish visible rollback from durable quarantine."""

from contextlib import closing
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path

import pytest

from ntv4.validation import publication


def _publish(root: Path, ops: publication.DurabilityOps) -> None:
    path = Path(__file__).with_name("test_publication.py")
    spec = spec_from_file_location("_publication_fixture", path)
    assert spec is not None and spec.loader is not None
    fixture = module_from_spec(spec)
    spec.loader.exec_module(fixture)
    with closing(publication.GenerationPublisher(root, durability=ops)) as publisher:
        fixture._fill_and_publish(publisher, run_id="durability")


def test_parent_sync_requires_directory_and_calls_fsync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class CoercedDescriptor(int):
        pass

    synced: list[int] = []
    fsync = os.fsync

    def record(descriptor: int) -> None:
        fsync(descriptor)
        synced.append(descriptor)

    ops = publication.DurabilityOps()
    parent = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        with (tmp_path / "file").open("xb") as regular, monkeypatch.context() as patch:
            patch.setattr(os, "fsync", record)
            with pytest.raises(TypeError, match="exact integer"):
                ops.fsync_directory_fd(CoercedDescriptor(parent))
            with pytest.raises(ValueError, match="not reference a directory"):
                ops.fsync_directory_fd(regular.fileno())
            assert not synced
            ops.fsync_directory_fd(parent)
            assert synced == [parent]
    finally:
        os.close(parent)


def test_atomic_rename_error_preserves_staging_and_cause(tmp_path: Path) -> None:
    failure = OSError("injected publish rename failure")

    class FailRename(publication.DurabilityOps):
        def atomic_rename_at(self, *args: object) -> None:
            raise failure

    with pytest.raises(publication.PublicationIntegrityError) as caught:
        _publish(tmp_path, FailRename())
    assert str(caught.value) == "atomic generation rename failed"
    assert caught.value.__cause__ is failure
    assert (tmp_path / "staging/durability/COMMITTED.json").is_file()
    assert not any((tmp_path / "generations").iterdir())


@pytest.mark.parametrize("rollback_fault", [None, "rename", "generations", "staging"])
def test_quarantine_requires_rename_and_both_parent_syncs(
    tmp_path: Path, rollback_fault: str | None
) -> None:
    staged = tmp_path / "staging/durability"
    generations = tmp_path / "generations"
    publish_error = OSError("injected post-rename sync failure")
    rollback_error = OSError(f"injected rollback failure: {rollback_fault}")
    synced = []

    class FailAfterRename(publication.DurabilityOps):
        def atomic_rename_at(self, src_fd, src, dst_fd, dst):
            if dst == staged.name and rollback_fault == "rename":
                raise rollback_error
            super().atomic_rename_at(src_fd, src, dst_fd, dst)

        def fsync_directory_fd(self, descriptor: int) -> None:
            if not staged.exists():
                assert os.path.samefile(descriptor, generations)
                assert list(generations.glob("*/COMMITTED.json"))
                raise publish_error
            parent = Path(os.readlink(f"/proc/self/fd/{descriptor}"))
            if rollback_fault is not None and parent == tmp_path / rollback_fault:
                raise rollback_error
            super().fsync_directory_fd(descriptor)
            synced.append(parent)

    with pytest.raises(publication.PublicationIntegrityError) as caught:
        _publish(tmp_path, FailAfterRename())
    if rollback_fault is None:
        assert str(caught.value) == (
            "post-rename generation validation failed; generation quarantined"
        )
        assert caught.value.__cause__ is publish_error
        assert synced == [generations, staged.parent]
    else:
        assert str(caught.value) == (
            "post-rename generation validation failed and quarantine failed"
        )
        assert caught.value.__cause__ is rollback_error
        assert rollback_error.__context__ is publish_error

    if rollback_fault == "rename":
        assert not staged.exists()
    else:
        assert (staged / "COMMITTED.json").is_file()
        assert not any(generations.iterdir())
