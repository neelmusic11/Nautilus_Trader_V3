#!/usr/bin/env bash
# bootstrap.sh — installs Docker + system deps on a fresh Linux machine
# (Ubuntu/Debian/Fedora). Cross-platform users: see ../installer/install.sh
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# ── Colors ──────────────────────────────────────────────────────────────────
RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'
log()    { echo -e "${BLU}[bootstrap]${RST} $*"; }
ok()     { echo -e "${GRN}[ ok ]${RST} $*"; }
warn()   { echo -e "${YEL}[warn]${RST} $*"; }
fatal()  { echo -e "${RED}[FAIL]${RST} $*" >&2; exit 1; }

# ── OS detection ────────────────────────────────────────────────────────────
detect_os() {
  if [[ -f /etc/os-release ]]; then
    # shellcheck source=/dev/null
    . /etc/os-release
    echo "${ID:-unknown}"
  else
    echo "unknown"
  fi
}

OS="$(detect_os)"
case "$OS" in
  ubuntu|debian)        DISTRO="debian-family" ;;
  fedora|rhel|centos|rocky|almalinux) DISTRO="redhat-family" ;;
  *)
    fatal "Unsupported OS: $OS. Use installer/install.sh for cross-platform support."
    ;;
esac
ok "Detected OS: $OS ($DISTRO)"

# ── Sudo guard ──────────────────────────────────────────────────────────────
if [[ $EUID -ne 0 ]] && ! command -v sudo >/dev/null 2>&1; then
  fatal "Need root or sudo. Re-run as root or install sudo first."
fi
SUDO=""; [[ $EUID -ne 0 ]] && SUDO="sudo"

# ── Install per distro ──────────────────────────────────────────────────────
install_debian() {
  log "Updating apt cache"
  $SUDO apt-get update -qq
  log "Installing prerequisites (curl, ca-certificates, gnupg, lsb-release)"
  $SUDO apt-get install -y -qq ca-certificates curl gnupg lsb-release git make python3-venv

  if ! command -v docker >/dev/null 2>&1; then
    log "Installing Docker via official get.docker.com script"
    curl -fsSL https://get.docker.com -o /tmp/get-docker.sh
    $SUDO sh /tmp/get-docker.sh
    rm /tmp/get-docker.sh
  else
    ok "docker already installed: $(docker --version)"
  fi

  if ! docker compose version >/dev/null 2>&1; then
    log "Installing docker-compose-plugin"
    $SUDO apt-get install -y -qq docker-compose-plugin
  fi
}

install_redhat() {
  log "Installing prerequisites (dnf)"
  $SUDO dnf install -y -q dnf-plugins-core curl ca-certificates git make python3 || \
    $SUDO yum install -y -q dnf-plugins-core curl ca-certificates git make python3

  if ! command -v docker >/dev/null 2>&1; then
    log "Installing Docker CE from docker.com repo"
    $SUDO dnf config-manager --add-repo https://download.docker.com/linux/fedora/docker-ce.repo 2>/dev/null || \
      $SUDO yum config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo
    $SUDO dnf install -y -q docker-ce docker-ce-cli containerd.io docker-compose-plugin || \
      $SUDO yum install -y -q docker-ce docker-ce-cli containerd.io docker-compose-plugin
  else
    ok "docker already installed: $(docker --version)"
  fi

  log "Enabling + starting Docker daemon"
  $SUDO systemctl enable --now docker
}

case "$DISTRO" in
  debian-family) install_debian ;;
  redhat-family) install_redhat ;;
esac

# ── Add invoking user to docker group ───────────────────────────────────────
TARGET_USER="${SUDO_USER:-$(id -un)}"
if ! id -nG "$TARGET_USER" 2>/dev/null | grep -qw docker; then
  log "Adding '$TARGET_USER' to docker group"
  $SUDO usermod -aG docker "$TARGET_USER"
  warn "User '$TARGET_USER' was added to the docker group."
  warn "Log out and log back in (or run: newgrp docker) before continuing."
fi

# ── Final verification ──────────────────────────────────────────────────────
echo ""
log "Verification:"
docker --version           && ok "docker:  $(docker --version)"           || fatal "docker not found after install"
docker compose version     && ok "compose: $(docker compose version | head -1)" || fatal "compose not found after install"
git --version              && ok "git:     $(git --version)"              || fatal "git not found"
python3 --version          && ok "python3: $(python3 --version)"          || warn "python3 not found (only needed for local SDK dev)"

echo ""
ok "Bootstrap complete. Next steps:"
echo "  1. Re-login if you were just added to the docker group: newgrp docker"
echo "  2. Generate secrets: ./scripts/init-secrets.sh"
echo "  3. Start the stack: ./scripts/start.sh"
