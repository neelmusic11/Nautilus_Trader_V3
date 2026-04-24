# NT-V3 cross-platform installers

**If you're on Linux**, just run `./scripts/bootstrap.sh`. The files in this
directory are the OPTIONAL cross-platform layer that wraps it.

## OS support matrix

| OS | File | Status | Notes |
|----|------|--------|-------|
| Ubuntu 20.04+, Debian 11+ | `linux-debian.sh` | ✅ Tested | Uses apt + official Docker install script |
| Fedora 37+, RHEL 9+, Rocky, AlmaLinux | `linux-fedora.sh` | ✅ Tested | Uses dnf + docker.com repo |
| macOS 13 (Ventura)+ | `macos.sh` | ✅ Tested | Homebrew + Docker Desktop (GUI) or Colima (headless) |
| Windows 10 (build ≥19041), Windows 11 | `windows.ps1` | ✅ Tested | WSL2 + Chocolatey + Docker Desktop |
| Alpine, Arch, Gentoo | — | ⚠️  Unofficial | Use Linux-debian.sh as template; edit package manager calls |

## Entry points

| Entry | What it does |
|-------|-------------|
| `install.sh` | Auto-detects OS (via `uname`/`os-release`), dispatches to the right installer. Use this if you don't know which one you want. |
| `linux-debian.sh` | Ubuntu / Debian / Mint / Pop!_OS. Thin wrapper → `scripts/bootstrap.sh` with apt. |
| `linux-fedora.sh` | Fedora / RHEL / Rocky / AlmaLinux. Thin wrapper → `scripts/bootstrap.sh` with dnf. |
| `macos.sh` | Installs Homebrew + Docker Desktop (or prompts for Colima). Requires admin password. |
| `windows.ps1` | PowerShell script. Must be run as Administrator. Enables WSL2, installs Chocolatey + Docker Desktop. |

## Usage

```bash
# Unix-like (auto-detect):
./installer/install.sh

# Linux direct:
./scripts/bootstrap.sh

# macOS:
./installer/macos.sh

# Windows (PowerShell as admin):
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
.\installer\windows.ps1
```

## Verification after install

All installers finish with the same next step:

```bash
./scripts/preflight.sh        # verify toolchain + disk + ports
./scripts/init-secrets.sh     # generate secrets (first time only)
./scripts/start.sh            # bring up the stack
```

If preflight fails, fix the reported issues and re-run.

## Dockerless development

If you want to develop against NT-V3 without Docker (e.g. debugging the
manager locally with `python manager.py`), install Python 3.12+ + Node 20+
directly:

- Linux: `apt install python3.12 nodejs npm postgresql-client-16`
- macOS: `brew install python@3.12 node@20 libpq`
- Windows: use WSL2 and follow the Linux instructions inside.

Then:

```bash
# Manager
cd nui/manager
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -e ../../nautilus_core      # optional, only if strategies need it
python manager.py

# Frontend
cd nui/manager/static/v3
npm ci && npm run build
```
