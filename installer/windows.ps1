# installer/windows.ps1 — Windows 10/11 installer for NT-V3
#
# Run from PowerShell as Administrator:
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
#   .\installer\windows.ps1
#
# Installs:
#   • WSL2 (if not present) — required for Docker Desktop
#   • Chocolatey (if not present) — package manager
#   • git, make, curl via Chocolatey
#   • Docker Desktop (requires reboot + GUI)
#
# After Docker Desktop is running:
#   wsl -d Ubuntu
#   cd /mnt/c/path/to/NT-V3 (or clone inside WSL filesystem for better perf)
#   ./scripts/init-secrets.sh
#   ./scripts/start.sh

$ErrorActionPreference = "Stop"

function Info  { param($m) Write-Host "[windows] $m" -ForegroundColor Cyan }
function Ok    { param($m) Write-Host "[ ok ] $m"   -ForegroundColor Green }
function Warn  { param($m) Write-Host "[warn] $m"   -ForegroundColor Yellow }
function Die   { param($m) Write-Host "[FAIL] $m"   -ForegroundColor Red; exit 1 }

# ── Admin check ─────────────────────────────────────────────────────────────
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
  Die "Must be run as Administrator. Re-open PowerShell → Run as Administrator → retry."
}

# ── Windows version check ───────────────────────────────────────────────────
$osv = [System.Environment]::OSVersion.Version
if ($osv.Build -lt 19041) {
  Warn "Windows Build $($osv.Build) is older than 19041 (20H1). WSL2 requires 19041+."
  Warn "Update Windows, then retry."
  exit 1
}
Ok "Windows Build $($osv.Build) OK"

# ── WSL2 ────────────────────────────────────────────────────────────────────
Info "Checking WSL2..."
$wsl = (Get-WindowsOptionalFeature -Online -FeatureName Microsoft-Windows-Subsystem-Linux).State
if ($wsl -ne "Enabled") {
  Info "Enabling WSL feature..."
  Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Windows-Subsystem-Linux -NoRestart | Out-Null
}
$vm = (Get-WindowsOptionalFeature -Online -FeatureName VirtualMachinePlatform).State
if ($vm -ne "Enabled") {
  Info "Enabling Virtual Machine Platform..."
  Enable-WindowsOptionalFeature -Online -FeatureName VirtualMachinePlatform -NoRestart | Out-Null
}
# Install WSL2 kernel update + set default = 2
try { wsl --set-default-version 2 } catch { Warn "wsl --set-default-version 2 failed (may need reboot)" }
Ok "WSL2 ready"

# ── Chocolatey ──────────────────────────────────────────────────────────────
if (-not (Get-Command choco -ErrorAction SilentlyContinue)) {
  Info "Installing Chocolatey..."
  Set-ExecutionPolicy Bypass -Scope Process -Force
  [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.ServicePointManager]::SecurityProtocol -bor 3072
  iex ((New-Object System.Net.WebClient).DownloadString('https://community.chocolatey.org/install.ps1')) | Out-Null
}
Ok "Chocolatey: $(choco --version)"

# ── CLI tools ───────────────────────────────────────────────────────────────
foreach ($t in @("git", "make", "curl")) {
  if (-not (Get-Command $t -ErrorAction SilentlyContinue)) {
    Info "choco install $t"
    choco install $t -y | Out-Null
  } else {
    Ok "$t already installed"
  }
}

# ── Docker Desktop ──────────────────────────────────────────────────────────
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  Info "Installing Docker Desktop via Chocolatey..."
  choco install docker-desktop -y | Out-Null
  Warn "Docker Desktop installed. Reboot required."
  Warn "After reboot: start Docker Desktop, accept EULA, wait for engine to start."
} else {
  Ok "Docker already installed: $(docker --version)"
}

Ok "Windows installer complete."
Write-Host ""
Write-Host "Next steps:"
Write-Host "  1. Reboot if Docker Desktop was just installed"
Write-Host "  2. Open Docker Desktop, wait for 'Engine running'"
Write-Host "  3. Install an Ubuntu WSL distro:  wsl --install -d Ubuntu"
Write-Host "  4. Enter WSL:                     wsl -d Ubuntu"
Write-Host "  5. Clone or mount NT-V3 inside WSL (better filesystem performance than /mnt/c/)"
Write-Host "  6. Run:  ./scripts/init-secrets.sh && ./scripts/start.sh"
