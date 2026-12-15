#Requires -Version 5.1
<#
.SYNOPSIS
    LocalFlow Desktop Agent Installer for Windows.

.DESCRIPTION
    Installs the LocalFlow desktop agent with global hotkey support.
    Clones the repository and installs the agent as a uv-managed tool, which
    provides the `localflow-agent` and `localflow-recover` console commands.
    Also creates Start Menu shortcuts for both.

    Requires uv (https://astral.sh/uv). If uv is missing it is installed
    automatically.

.EXAMPLE
    # Run directly from the web:
    # irm https://dictate.agentmemorylabs.com/api/download?platform=windows | iex

    # Or run locally:
    .\install-agent.ps1
#>

$ErrorActionPreference = "Stop"
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }

# Configuration
$RepoUrl = "https://github.com/jarmen423/localflow.git"
$InstallDir = "$env:USERPROFILE\.localflow\localflow"

function Write-Step($msg) { Write-Host "==> $msg" -ForegroundColor Cyan }
function Write-Ok($msg)  { Write-Host "   + $msg" -ForegroundColor Green }
function Write-Warn($msg){ Write-Host "   ! $msg" -ForegroundColor Yellow }

Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  LocalFlow Desktop Agent Installer" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

# --- Check Git ---
Write-Step "Checking for Git..."
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Host "ERROR: Git is not installed or not in PATH." -ForegroundColor Red
    Write-Host "Please install Git from https://git-scm.com/download/win"
    exit 1
}
Write-Ok "Found Git"

# --- Ensure uv is installed ---
Write-Step "Checking for uv..."
$UvCmd = Get-Command uv -ErrorAction SilentlyContinue
if (-not $UvCmd) {
    Write-Warn "uv not found. Installing uv..."
    try {
        $installScript = (Invoke-WebRequest -Uri "https://astral.sh/uv/install.ps1" -UseBasicParsing -TimeoutSec 30).Content
        & powershell -ExecutionPolicy Bypass -Command $installScript
        # Refresh PATH for this session so `uv` resolves immediately.
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
        $UvCmd = Get-Command uv -ErrorAction SilentlyContinue
    } catch {
        Write-Host "ERROR: Could not install uv automatically." -ForegroundColor Red
        Write-Host "Please install uv manually: https://docs.astral.sh/uv/getting-started/installation/"
        exit 1
    }
}
if (-not $UvCmd) {
    Write-Host "ERROR: uv is still not on PATH. Open a new terminal and re-run, or install manually:" -ForegroundColor Red
    Write-Host "  https://docs.astral.sh/uv/getting-started/installation/"
    exit 1
}
$UvVersion = & uv --version 2>&1
Write-Ok "Found $UvVersion"

# --- Clone or update repo ---
Write-Step "Downloading LocalFlow agent..."
if (Test-Path $InstallDir) {
    Write-Warn "Existing installation found at $InstallDir"
    Write-Warn "Updating..."
    Set-Location $InstallDir
    git pull --quiet
} else {
    New-Item -ItemType Directory -Path (Split-Path $InstallDir) -Force | Out-Null
    git clone --depth 1 $RepoUrl $InstallDir --quiet
}
Set-Location $InstallDir
Write-Ok "Agent files ready at $InstallDir"

# --- Install the agent as a uv tool (editable so `git pull` updates it) ---
Write-Step "Installing agent via uv (this may take a minute on first run)..."
uv tool install --editable --force .
if ($LASTEXITCODE -ne 0) {
    Write-Warn "Default Python resolution failed; retrying with Python 3.12..."
    uv tool install --editable --force --python 3.12 .
    if ($LASTEXITCODE -ne 0) {
        Write-Host "ERROR: uv tool install failed (exit $LASTEXITCODE)." -ForegroundColor Red
        exit $LASTEXITCODE
    }
}
Write-Ok "Agent installed"

# Refresh PATH so the new scripts resolve in this session.
$LocalBin = "$env:USERPROFILE\.local\bin"
$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $UserPath) {
    [Environment]::SetEnvironmentVariable("Path", $LocalBin, "User")
} elseif ($UserPath -notlike "*$LocalBin*") {
    [Environment]::SetEnvironmentVariable("Path", "$UserPath;$LocalBin", "User")
}
if ($env:Path -notlike "*$LocalBin*") {
    $env:Path = "$LocalBin;$env:Path"
}

$AgentExe = (Get-Command localflow-agent -ErrorAction SilentlyContinue).Source
if (-not $AgentExe -and (Test-Path "$LocalBin\localflow-agent.exe")) {
    $AgentExe = "$LocalBin\localflow-agent.exe"
}
Write-Ok "Desktop app launcher: localflow (windowless GUI)"
Write-Ok "Console commands:     localflow-agent, localflow-recover"

# --- Install native GPU shader pill binary (localflow-pill.exe) ---
Write-Step "Installing native GPU shader pill (localflow-pill)..."
New-Item -ItemType Directory -Path $LocalBin -Force | Out-Null
$PillDest = Join-Path $LocalBin "localflow-pill.exe"
$PillUrl = "https://github.com/jarmen423/localflow/releases/latest/download/localflow-pill-windows-x86_64.exe"
$PillReady = $false
try {
    $PillTmp = "$PillDest.tmp"
    Invoke-WebRequest -Uri $PillUrl -OutFile $PillTmp -UseBasicParsing -TimeoutSec 45
    if ((Test-Path $PillTmp) -and ((Get-Item $PillTmp).Length -gt 200000)) {
        Move-Item -Path $PillTmp -Destination $PillDest -Force
        $PillReady = $true
        Write-Ok "Installed prebuilt GPU shader pill: $PillDest"
    } else {
        Remove-Item $PillTmp -Force -ErrorAction SilentlyContinue
    }
} catch {
    Remove-Item "$PillDest.tmp" -Force -ErrorAction SilentlyContinue
}
if (-not $PillReady) {
    if ((Get-Command cargo -ErrorAction SilentlyContinue) -and (Test-Path "$InstallDir\pill\build-win.ps1")) {
        Write-Warn "Prebuilt pill download unavailable; building locally with Cargo..."
        try {
            & "$InstallDir\pill\build-win.ps1" -Jobs 2
            if (Test-Path $PillDest) {
                $PillReady = $true
                Write-Ok "Built GPU shader pill locally: $PillDest"
            }
        } catch {
            Write-Warn "Local pill build failed: $_"
        }
    }
}
if (-not $PillReady) {
    Write-Warn "GPU shader pill binary not installed (will fall back to basic Tkinter overlay)."
}

# --- Register LocalFlow in the Windows Start Menu with custom icon ---
Write-Step "Registering LocalFlow desktop app in Start Menu..."
if ($AgentExe -and (Test-Path $AgentExe)) {
    & $AgentExe --install-app
    Write-Ok "Start Menu app registered (search 'LocalFlow' in Start)"
} else {
    Write-Warn "Could not locate localflow-agent.exe to register Start Menu shortcuts."
    Write-Warn "Run 'localflow-agent --install-app' after restarting your terminal."
}

# --- Anonymous install ping (no PII, fails silently) ---
try {
    Invoke-RestMethod -Uri "https://dictate.agentmemorylabs.com/api/install-ping?platform=windows" -Method GET -TimeoutSec 5 | Out-Null
} catch {
    # Silently ignore ping failures
}

# --- Summary ---
Write-Host ""
Write-Host "============================================" -ForegroundColor Green
Write-Host "  Installation Complete!" -ForegroundColor Green
Write-Host "============================================" -ForegroundColor Green
Write-Host ""
Write-Host "Launch LocalFlow (no terminal required!):"
Write-Host "  Open Start Menu and search:  LocalFlow" -ForegroundColor Cyan
Write-Host "  (Runs silently in your Windows System Tray — right-click tray icon to enable 'Start with Windows'.)" -ForegroundColor Gray
Write-Host "  Or from terminal:            localflow-agent" -ForegroundColor Gray
Write-Host ""
Write-Host "Dictation hotkeys (hold to record, release to paste):"
Write-Host "  Alt+L  - Raw dictation" -ForegroundColor Gray
Write-Host "  Alt+M  - AI formatting (outlines, lists)" -ForegroundColor Gray
Write-Host "  Alt+T  - Translate mode (speak any language -> English)" -ForegroundColor Gray
Write-Host "  Alt+A  - Voice agent (ask a question, web-search grounded answer)" -ForegroundColor Gray
Write-Host "  Alt+.  - Toggle dictation (press once to start, again to stop)" -ForegroundColor Gray
Write-Host "  Alt+J  - Format selected text" -ForegroundColor Gray
Write-Host "  Alt+N  - Cleanup selected text" -ForegroundColor Gray
Write-Host ""
Write-Host "Highlight-to-Speech (TTS) & Pill:"
Write-Host "  Alt+R       - Read highlighted text aloud" -ForegroundColor Gray
Write-Host "  Alt+P       - Pause / resume speech" -ForegroundColor Gray
Write-Host "  Alt+[ / ]   - Seek back / forward 1 second" -ForegroundColor Gray
Write-Host "  Alt+X       - Stop / skip speech" -ForegroundColor Gray
Write-Host "  Customize pill colors: Start Menu > LocalFlow > LocalFlow Color Picker" -ForegroundColor Cyan
Write-Host "    (or run: localflow-agent --color-picker)" -ForegroundColor Gray
Write-Host ""
Write-Host "Failed transcription recovery:"
Write-Host "  Open the Recovery Console:  Start Menu > LocalFlow > LocalFlow Recovery" -ForegroundColor Cyan
Write-Host "    (or run: localflow-recover)" -ForegroundColor Gray
Write-Host "  List saved recordings:      localflow-agent --list-failed-recordings" -ForegroundColor Gray
Write-Host "  Retry the newest:           localflow-agent --retry-latest-failed" -ForegroundColor Gray
Write-Host "  Saved recordings folder:    $env:USERPROFILE\.localflow\failed-recordings" -ForegroundColor Gray
Write-Host "  Default retention: 72 hours" -ForegroundColor Gray
Write-Host ""
Write-Host "Updates:"
Write-Host "  cd $InstallDir ; git pull ; uv tool install --editable --force ." -ForegroundColor Gray
Write-Host ""
Write-Warn "On first run, enter your Groq API key if prompted."
Write-Host ""

# First-run detection: if ~/.localflow/config.json has no api_key, offer
# to run the setup wizard. This is much friendlier than dropping the user
# straight into the background agent which would silently fail to transcribe.
$ConfigPath = Join-Path $env:USERPROFILE ".localflow\config.json"
$HasApiKey = $false
if (Test-Path $ConfigPath) {
    try {
        $Existing = Get-Content $ConfigPath -Raw -ErrorAction SilentlyContinue | ConvertFrom-Json -ErrorAction SilentlyContinue
        if ($Existing -and $Existing.api_key -and $Existing.api_key -notlike "your_*") {
            $HasApiKey = $true
        }
    } catch { }
}
if (-not $HasApiKey) {
    $IsInteractive = $true
    try {
        if ([Console]::IsInputRedirected) { $IsInteractive = $false }
    } catch {
        $IsInteractive = $false
    }
    if ($IsInteractive) {
        Write-Step "First-run setup detected — launching the setup wizard..."
        Write-Host "  (The wizard will save your Groq API key and validate the install.)"
        Write-Host ""
        try {
            & localflow-agent --setup
        } catch {
            Write-Warn "Setup wizard failed. You can re-run it any time with: localflow-agent --setup"
        }
    } else {
        Write-Warn "No Groq API key found yet. Run 'localflow-agent --setup' (or launch LocalFlow from Start Menu) to enter your key."
    }
}
Write-Host ""
