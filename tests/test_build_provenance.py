import re
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
MANAGER_DOCKERFILE = REPO / "nui" / "manager" / "Dockerfile"
RUNNER_DOCKERFILE = REPO / "runner" / "Dockerfile"
RUNNER_RUNTIME_LOCK = REPO / "runner" / "requirements-runtime.lock"
COMPOSE = REPO / "docker-compose.yml"
DOCKERIGNORE = REPO / ".dockerignore"
START_SH = REPO / "scripts" / "start.sh"
ADMIN_PY = REPO / "nui" / "manager" / "routers" / "admin.py"


def test_manager_and_runner_images_bake_build_provenance_labels():
    for path in (MANAGER_DOCKERFILE, RUNNER_DOCKERFILE):
        src = path.read_text(encoding="utf-8")
        for token in (
            "ARG NTV3_BUILD_COMMIT",
            "ARG NTV3_BUILD_BRANCH",
            "ARG NTV3_BUILD_DATE",
            "org.opencontainers.image.revision",
            "org.opencontainers.image.created",
            "org.opencontainers.image.source",
        ):
            assert token in src, f"{path} missing {token}"


def test_manager_and_runner_compose_build_args_are_wired():
    src = COMPOSE.read_text(encoding="utf-8")
    for token in (
        "NTV3_BUILD_COMMIT: ${NTV3_BUILD_COMMIT:-unknown}",
        "NTV3_BUILD_BRANCH: ${NTV3_BUILD_BRANCH:-unknown}",
        "NTV3_BUILD_DATE: ${NTV3_BUILD_DATE:-unknown}",
    ):
        assert token in src


def test_runner_start_script_build_args_are_wired():
    src = START_SH.read_text(encoding="utf-8")
    for token in (
        '--build-arg NTV3_BUILD_COMMIT="${NTV3_BUILD_COMMIT}"',
        '--build-arg NTV3_BUILD_BRANCH="${NTV3_BUILD_BRANCH}"',
        '--build-arg NTV3_BUILD_DATE="${NTV3_BUILD_DATE}"',
    ):
        assert token in src


def test_runner_build_context_excludes_branch_local_compiled_artifacts():
    src = DOCKERIGNORE.read_text(encoding="utf-8")

    # The local-mode image must compile from source inside its Python 3.12
    # builder. Branch-local Python 3.13 extensions, virtualenvs, and build
    # output are both unusable there and can add gigabytes to the context.
    for token in (
        "nautilus_core/.venv/",
        "nautilus_core/build/",
        "nautilus_core/target/",
        "nautilus_core/**/*.so",
    ):
        assert token in src


def test_runner_numpy_and_pyarrow_runtime_are_compatibly_pinned():
    lines = RUNNER_RUNTIME_LOCK.read_text(encoding="utf-8").splitlines()

    for pin in ("numpy==1.26.4", "pyarrow==22.0.0"):
        entries = [line.split() for line in lines if line.startswith(f"{pin} ")]
        assert len(entries) == 1, f"expected one exact {pin} lock entry"
        assert entries[0][0] == pin
        assert entries[0][1:]
        assert all(
            re.fullmatch(r"--hash=sha256:[0-9a-f]{64}", item)
            for item in entries[0][1:]
        ), f"{pin} must be fully hash-pinned"


def test_admin_build_info_route_is_registered():
    src = ADMIN_PY.read_text(encoding="utf-8")
    assert '@router.get("/build_info")' in src


def test_collect_build_info_reads_runtime_env(monkeypatch):
    from nui.manager.build_info import collect_build_info

    monkeypatch.setenv("NTV3_COMPONENT", "manager")
    monkeypatch.setenv("NTV3_IMAGE", "nt-v3-manager:latest")
    monkeypatch.setenv("NTV3_BUILD_COMMIT", "abc123")
    monkeypatch.setenv("NTV3_BUILD_BRANCH", "phase-15")
    monkeypatch.setenv("NTV3_BUILD_DATE", "2026-06-20T00:00:00Z")
    monkeypatch.setenv("NTV3_NT_CORE_BUILD_MODE", "local")

    info = collect_build_info()

    assert info == {
        "component": "manager",
        "image": "nt-v3-manager:latest",
        "commit": "abc123",
        "branch": "phase-15",
        "build_date": "2026-06-20T00:00:00Z",
        "nt_core_build_mode": "local",
    }
