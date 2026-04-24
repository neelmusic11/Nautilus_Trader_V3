#!/usr/bin/env bash
# macos.sh — install Docker Desktop + Homebrew deps on macOS 13+
#
# Prereq: macOS 13 (Ventura) or later, admin password, internet.
# This script installs:
#   • Homebrew (if not present)
#   • git, make, curl (if not present)
#   • Docker Desktop for Mac (requires GUI install + accept EULA)
#
# For headless macOS (CI runners etc.), use Colima instead — see bottom.

set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'
log()   { echo -e "${BLU}[macos]${RST} $*"; }
ok()    { echo -e "${GRN}[ ok ]${RST} $*"; }
warn()  { echo -e "${YEL}[warn]${RST} $*"; }
die()   { echo -e "${RED}[FAIL]${RST} $*" >&2; exit 1; }

[[ "$(uname -s)" == "Darwin" ]] || die "This installer is macOS-only."

# Check macOS version
OSX_MAJOR=$(sw_vers -productVersion | cut -d. -f1)
[[ "$OSX_MAJOR" -ge 13 ]] || warn "macOS $(sw_vers -productVersion) detected. NT-V3 targets macOS 13+; older versions may work but aren't tested."

# ── Homebrew ────────────────────────────────────────────────────────────────
if ! command -v brew >/dev/null 2>&1; then
  log "Installing Homebrew..."
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
  # Add brew to PATH for this session
  if [[ -d /opt/homebrew ]]; then
    eval "$(/opt/homebrew/bin/brew shellenv)"
  elif [[ -d /usr/local/Homebrew ]]; then
    eval "$(/usr/local/bin/brew shellenv)"
  fi
else
  ok "Homebrew already installed: $(brew --version | head -1)"
fi

# ── CLI tools ───────────────────────────────────────────────────────────────
for t in git curl make; do
  if command -v "$t" >/dev/null 2>&1; then
    ok "$t already present"
  else
    log "brew install $t"
    brew install "$t"
  fi
done

# ── Docker ──────────────────────────────────────────────────────────────────
if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  ok "Docker already installed: $(docker --version)"
else
  echo ""
  echo "Docker is not installed. Two options:"
  echo ""
  echo "  ${BLU}A) Docker Desktop${RST} (recommended — has GUI, includes compose)"
  echo "     brew install --cask docker"
  echo "     Then open /Applications/Docker.app, accept EULA, finish onboarding."
  echo ""
  echo "  ${BLU}B) Colima${RST} (headless, open-source, CLI-only)"
  echo "     brew install colima docker docker-compose"
  echo "     colima start --cpu 4 --memory 4"
  echo ""
  read -p "Install Docker Desktop now via Homebrew? [y/N] " ans
  case "$ans" in
    y|Y)
      log "brew install --cask docker"
      brew install --cask docker
      ok "Docker Desktop installed. Now open Docker.app and complete onboarding."
      warn "After Docker Desktop is running, re-run: ./scripts/preflight.sh"
      exit 0
      ;;
    *)
      warn "Skipping Docker install. Install manually then re-run preflight."
      exit 0
      ;;
  esac
fi

ok "macOS installer complete."
echo "Next: ./scripts/init-secrets.sh && ./scripts/start.sh"
