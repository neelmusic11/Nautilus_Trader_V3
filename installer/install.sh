#!/usr/bin/env bash
# installer/install.sh — cross-platform dispatcher
# Detects the host OS and delegates to the appropriate installer.
# This is the OPTIONAL cross-platform layer on top of scripts/bootstrap.sh
# (which is Linux-only). For pure Linux users, `scripts/bootstrap.sh` is simpler.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT/installer"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'

UNAME=$(uname -s 2>/dev/null || echo Unknown)
echo -e "${BLU}NT-V3 cross-platform installer${RST}"
echo "Detecting OS..."

case "$UNAME" in
  Linux)
    if [[ -f /etc/os-release ]]; then
      # shellcheck source=/dev/null
      . /etc/os-release
      case "${ID:-unknown}" in
        ubuntu|debian|linuxmint|pop)
          echo "→ Debian-family Linux detected ($PRETTY_NAME)"
          exec ./linux-debian.sh
          ;;
        fedora|rhel|centos|rocky|almalinux|ol)
          echo "→ Red Hat-family Linux detected ($PRETTY_NAME)"
          exec ./linux-fedora.sh
          ;;
        *)
          echo -e "${YEL}Unknown Linux distro: ${ID}${RST}"
          echo "Falling back to scripts/bootstrap.sh which may or may not work."
          exec "$REPO_ROOT/scripts/bootstrap.sh"
          ;;
      esac
    else
      echo -e "${YEL}Unknown Linux (no /etc/os-release)${RST}"
      exec "$REPO_ROOT/scripts/bootstrap.sh"
    fi
    ;;
  Darwin)
    echo "→ macOS detected ($(sw_vers -productVersion 2>/dev/null || echo unknown))"
    exec ./macos.sh
    ;;
  MINGW*|MSYS*|CYGWIN*)
    echo -e "${RED}Windows detected but you're in a Unix shell.${RST}"
    echo "Run installer/windows.ps1 from PowerShell as Administrator instead."
    exit 1
    ;;
  *)
    echo -e "${RED}Unsupported OS: $UNAME${RST}"
    echo "Supported: Linux (Debian/Ubuntu/Fedora/RHEL), macOS 13+, Windows 10/11"
    exit 1
    ;;
esac
