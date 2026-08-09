param(
    [string]$Tag = "",
    [string]$GitHubRepo = "neelmusic11/Nautilus_Trader_V3",
    [string]$WheelDir = "",
    [switch]$Install
)

$ErrorActionPreference = "Stop"

function Write-Info($Message) {
    Write-Host "[install] $Message"
}

function Write-Ok($Message) {
    Write-Host "[ ok ] $Message"
}

function Get-GitHubToken {
    if ($env:GH_TOKEN) {
        return $env:GH_TOKEN
    }
    if ($env:GITHUB_TOKEN) {
        return $env:GITHUB_TOKEN
    }
    $gh = Get-Command gh -ErrorAction SilentlyContinue
    if ($gh) {
        $token = (& gh auth token 2>$null)
        if ($LASTEXITCODE -eq 0 -and $token) {
            return $token.Trim()
        }
    }
    return ""
}

function Invoke-GitHubJson($Uri, $Token) {
    $headers = @{ Accept = "application/vnd.github+json" }
    if ($Token) {
        $headers.Authorization = "Bearer $Token"
    }
    Invoke-RestMethod -Uri $Uri -Headers $headers
}

function Invoke-GitHubAssetDownload($Uri, $OutFile, $Token) {
    $headers = @{ Accept = "application/octet-stream" }
    if ($Token) {
        $headers.Authorization = "Bearer $Token"
    }
    Invoke-WebRequest -Uri $Uri -Headers $headers -OutFile $OutFile
}

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
if (-not $WheelDir) {
    $WheelDir = Join-Path $repoRoot "runner\wheelhouse\windows-amd64"
}
New-Item -ItemType Directory -Force -Path $WheelDir | Out-Null

if ($env:PROCESSOR_ARCHITECTURE -notin @("AMD64", "x86_64")) {
    throw "Unsupported Windows architecture '$env:PROCESSOR_ARCHITECTURE'. This helper expects 64-bit Windows and a win_amd64 wheel."
}

$token = Get-GitHubToken
if ($token) {
    Write-Ok "GitHub auth token found"
} else {
    Write-Host "[warn] no GitHub token detected - public-repo path only"
    Write-Host "[warn] for private repos, run 'gh auth login' or set GH_TOKEN"
}

$api = "https://api.github.com/repos/$GitHubRepo"
if (-not $Tag) {
    Write-Info "resolving latest release tag from github.com/$GitHubRepo"
    $latest = Invoke-GitHubJson "$api/releases/latest" $token
    $Tag = $latest.tag_name
}
if (-not $Tag) {
    throw "Could not resolve release tag. Pass -Tag vX.Y.Z."
}
Write-Ok "target tag: $Tag"

$release = Invoke-GitHubJson "$api/releases/tags/$Tag" $token
$wheelAsset = $release.assets | Where-Object { $_.name -like "nautilus_trader-*-win_amd64.whl" } | Select-Object -First 1
$sumsAsset = $release.assets | Where-Object { $_.name -eq "SHA256SUMS.txt" } | Select-Object -First 1

if (-not $wheelAsset) {
    throw "No win_amd64.whl asset found in release $Tag."
}
if (-not $sumsAsset) {
    throw "No SHA256SUMS.txt asset found in release $Tag."
}

$wheelPath = Join-Path $WheelDir $wheelAsset.name
$sumsPath = Join-Path $env:TEMP "ntv3-$Tag-SHA256SUMS.txt"

if (Test-Path $wheelPath) {
    Write-Info "wheel already on disk; verifying existing copy"
} else {
    Write-Info "downloading $($wheelAsset.name)"
    Invoke-GitHubAssetDownload "$api/releases/assets/$($wheelAsset.id)" $wheelPath $token
}

Write-Info "downloading SHA256SUMS.txt"
Invoke-GitHubAssetDownload "$api/releases/assets/$($sumsAsset.id)" $sumsPath $token

$expected = ""
foreach ($line in Get-Content $sumsPath) {
    $parts = $line.Trim() -split "\s+"
    if ($parts.Length -ge 2 -and ($parts[1] -eq $wheelAsset.name -or $parts[1] -eq "*$($wheelAsset.name)")) {
        $expected = $parts[0].ToLowerInvariant()
        break
    }
}
if (-not $expected) {
    Remove-Item -Force $wheelPath -ErrorAction SilentlyContinue
    throw "No SHA-256 entry for $($wheelAsset.name) in SHA256SUMS.txt."
}

$actual = (Get-FileHash -Algorithm SHA256 $wheelPath).Hash.ToLowerInvariant()
if ($actual -ne $expected) {
    Remove-Item -Force $wheelPath -ErrorAction SilentlyContinue
    throw "SHA-256 mismatch for $($wheelAsset.name). Expected $expected, got $actual."
}
Write-Ok "SHA-256 verified ($($expected.Substring(0, 16))...)"

if ($Install) {
    Write-Info "installing wheel with pip install"
    python -m pip install --upgrade $wheelPath
} else {
    Write-Ok "wheel staged at $wheelPath"
    Write-Info "next: python -m pip install --upgrade `"$wheelPath`""
}
