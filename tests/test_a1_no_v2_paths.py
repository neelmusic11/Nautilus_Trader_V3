"""A1: static V3 declarations and synthetic placeholders, not operator setup."""

import shlex
import stat
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPOSE = REPO_ROOT / "docker-compose.yml"
INSTALLER = REPO_ROOT / "scripts" / "init-secrets.sh"
V2_PATH_TOKEN = "/home/neelesh/Nautilus_Trader_V2"

DEMO = ("binance_demo_api_key", "binance_demo_api_secret")
LIVE = ("binance_live_api_key", "binance_live_api_secret")
SLOTS = DEMO + LIVE


def test_compose_secrets_section_has_no_v2_paths():
    """Check declarations as strings; never open a path supplied by Compose."""
    secrets_section = COMPOSE.read_text().split("\nservices:", 1)[0]
    assert V2_PATH_TOKEN not in secrets_section, (
        "docker-compose.yml secrets: section still references V2 directory. "
        "All secret files must be under ./secrets/."
    )
    declarations = yaml.safe_load(secrets_section)["secrets"]
    for name in SLOTS:
        assert declarations[name] == {"file": f"./secrets/{name}.secret"}


def _function_lines(source: str, name: str) -> list[str]:
    """Extract the installer's current shell function layout without executing it."""
    body = source.split(f"\n{name}() {{\n", 1)[1].split("\n}", 1)[0]
    return [line.strip() for line in body.splitlines()]


def test_binance_first_provision_allows_blank_slots():
    """First provision permits blanks even for demo; A1 requires populated demo files."""
    source = INSTALLER.read_text()
    prompts = [
        shlex.split(line, comments=True)
        for line in source.splitlines()
        if line.strip().startswith("prompt_secret ")
    ]
    for name in SLOTS:
        assert [args[3:] for args in prompts if args[1] == name] == [["blank-ok"]]
    prompt = _function_lines(source, "prompt_secret")
    assert 'blank-ok) write_secret "$name" ""; return ;;' in prompt
    assert 'write_secret "$name" "$value"' in prompt


@pytest.fixture
def placeholders(tmp_path: Path) -> Path:
    for name in SLOTS:
        path = tmp_path / f"{name}.secret"
        path.write_bytes(b"placeholder" if name in DEMO else b"")
        path.chmod(0o600)
    return tmp_path


def _assert_slots(root: Path, names: tuple[str, ...]) -> None:
    """Check only metadata of the synthetic slots."""
    for name in names:
        metadata = (root / f"{name}.secret").lstat()
        assert stat.S_ISREG(metadata.st_mode), f"{name}: expected a regular file"
        mode = stat.S_IMODE(metadata.st_mode)
        assert mode == 0o600, f"{name}: expected 0600, got {mode:04o}"
        if name in DEMO:
            assert metadata.st_size > 0, f"{name}: empty demo slot"


def test_binance_demo_secret_files_present(placeholders):
    _assert_slots(placeholders, DEMO)


def test_binance_live_secret_files_present_even_if_empty(placeholders):
    _assert_slots(placeholders, LIVE)


def test_binance_secret_file_permissions(placeholders):
    writer = _function_lines(INSTALLER.read_text(), "write_secret")
    assert 'local file="secrets/${name}.secret"' in writer
    assert 'chmod 600 "$file"' in writer
    _assert_slots(placeholders, SLOTS)


@pytest.mark.parametrize("name", SLOTS)
def test_missing_required_slot_is_rejected(placeholders, name):
    (placeholders / f"{name}.secret").unlink()
    with pytest.raises(FileNotFoundError, match=name):
        _assert_slots(placeholders, SLOTS)


@pytest.mark.parametrize("name", DEMO)
def test_empty_demo_slot_is_rejected(placeholders, name):
    (placeholders / f"{name}.secret").write_bytes(b"")
    with pytest.raises(AssertionError, match="empty demo"):
        _assert_slots(placeholders, SLOTS)


@pytest.mark.parametrize("mode", [0o640, 0o604, 0o700, 0o4600])
def test_unsafe_slot_mode_is_rejected(placeholders, mode):
    (placeholders / f"{LIVE[0]}.secret").chmod(mode)
    with pytest.raises(AssertionError, match="0600"):
        _assert_slots(placeholders, SLOTS)


def test_nonregular_slot_is_rejected(placeholders):
    path = placeholders / f"{DEMO[0]}.secret"
    path.unlink()
    path.mkdir()
    with pytest.raises(AssertionError, match="regular file"):
        _assert_slots(placeholders, SLOTS)


def test_symlink_to_valid_slot_is_rejected(placeholders):
    path = placeholders / f"{LIVE[1]}.secret"
    path.unlink()
    path.symlink_to(placeholders / f"{DEMO[0]}.secret")
    with pytest.raises(AssertionError, match="regular file"):
        _assert_slots(placeholders, SLOTS)
