<#
.SYNOPSIS
    Build `localflow-pill.exe` cleanly on Windows (works without Visual Studio Build Tools).
.DESCRIPTION
    Uses `stable-x86_64-pc-windows-gnullvm` + LLVM-MinGW (UCRT) when available, falling back
    to the active Cargo toolchain. Places Cargo intermediates on `%LOCALAPPDATA%` so network or
    small project drives never fill up, then installs `localflow-pill.exe` into `~/.local/bin/`.
#>
param(
    [int]$Jobs = 2,
    [switch]$DebugBuild
)

$ErrorActionPreference = "Stop"
$PillDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $PillDir

$env:CARGO_BUILD_JOBS = "$Jobs"
if (-not $env:CARGO_TARGET_DIR) {
    $env:CARGO_TARGET_DIR = Join-Path $env:LOCALAPPDATA "localflow-pill-target"
}
$TargetDir = $env:CARGO_TARGET_DIR

# Locate LLVM-MinGW (UCRT) for pure-LLVM Windows builds via stable-x86_64-pc-windows-gnullvm.
$clang = Get-Command x86_64-w64-mingw32-clang -ErrorAction SilentlyContinue
if (-not $clang) {
    $pkgHit = Get-ChildItem (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages") -Recurse -Filter "x86_64-w64-mingw32-clang.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($pkgHit) {
        $env:PATH = "$($pkgHit.DirectoryName);$env:PATH"
        $clang = $pkgHit
    }
}

$gnullvmRoot = Join-Path $env:USERPROFILE ".rustup\toolchains\stable-x86_64-pc-windows-gnullvm"
if ($clang -and (Test-Path $gnullvmRoot)) {
    $env:RUSTUP_TOOLCHAIN = "stable-x86_64-pc-windows-gnullvm"
    Write-Host "Using pure-LLVM toolchain: stable-x86_64-pc-windows-gnullvm" -ForegroundColor Cyan
}

cargo test -j $Jobs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if ($DebugBuild) {
    cargo build -j $Jobs
    $built = Join-Path $TargetDir "debug\localflow-pill.exe"
} else {
    cargo build --release -j $Jobs
    $built = Join-Path $TargetDir "release\localflow-pill.exe"
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$installDir = Join-Path $env:USERPROFILE ".local\bin"
New-Item -ItemType Directory -Force -Path $installDir | Out-Null
Copy-Item $built (Join-Path $installDir "localflow-pill.exe") -Force
Write-Host "Installed: $(Join-Path $installDir 'localflow-pill.exe')" -ForegroundColor Green
