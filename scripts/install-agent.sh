#!/bin/bash
# =============================================================================
# LocalFlow Desktop Agent Installer for macOS/Linux
# =============================================================================
# Clones the repository and installs the agent as a uv-managed tool, which
# provides the `localflow-agent` and `localflow-recover` console commands.
# Creates a Linux .desktop entry where supported.
#
# Requires uv (https://astral.sh/uv). If uv is missing it is installed
# automatically.
#
# Usage:
#   curl -fsSL https://dictate.agentmemorylabs.com/api/download?platform=macos | bash
#   # or for Linux:
#   curl -fsSL https://dictate.agentmemorylabs.com/api/download?platform=linux | bash
# =============================================================================

set -e

REPO_URL="https://github.com/jarmen423/localflow.git"
INSTALL_DIR="$HOME/.localflow/localflow"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

step() { echo -e "${CYAN}==>${NC} $1"; }
ok()   { echo -e "${GREEN}   +${NC} $1"; }
warn() { echo -e "${YELLOW}   !${NC} $1"; }

# Detect OS
OS="unknown"
if [[ "$OSTYPE" == "darwin"* ]]; then
    OS="macos"
elif [[ "$OSTYPE" == "linux-gnu"* ]]; then
    OS="linux"
fi

echo ""
echo "============================================"
echo -e "${CYAN}  LocalFlow Desktop Agent Installer${NC}"
echo "============================================"
echo ""

# --- Check Git ---
step "Checking for Git..."
if ! command -v git &>/dev/null; then
    echo -e "${RED}ERROR: Git is not installed or not in PATH.${NC}"
    echo "Please install Git from https://git-scm.com/downloads"
    exit 1
fi
ok "Found Git"

# --- Ensure uv is installed ---
step "Checking for uv..."
if ! command -v uv &>/dev/null; then
    warn "uv not found. Installing uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    # Make uv available in this session.
    export PATH="$HOME/.local/bin:$PATH"
    if ! command -v uv &>/dev/null; then
        echo -e "${RED}ERROR: uv is still not on PATH.${NC}"
        echo "Open a new terminal and re-run, or install manually:"
        echo "  https://docs.astral.sh/uv/getting-started/installation/"
        exit 1
    fi
fi
UV_VERSION=$(uv --version 2>&1)
ok "Found $UV_VERSION"

# --- Ensure ~/.local/bin is on PATH for this session ---
case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) export PATH="$HOME/.local/bin:$PATH" ;;
esac

# --- Clone or update repo ---
step "Downloading LocalFlow agent..."
if [ -d "$INSTALL_DIR" ]; then
    warn "Existing installation found at $INSTALL_DIR"
    warn "Updating..."
    cd "$INSTALL_DIR"
    git pull --quiet
else
    mkdir -p "$(dirname "$INSTALL_DIR")"
    git clone --depth 1 "$REPO_URL" "$INSTALL_DIR" --quiet
fi
cd "$INSTALL_DIR"
ok "Agent files ready at $INSTALL_DIR"

# --- Install the agent as a uv tool (editable so `git pull` updates it) ---
step "Installing agent via uv (this may take a minute on first run)..."
uv tool install --editable --force .
ok "Agent installed"
ok "Desktop app command: localflow"
ok "Console commands:    localflow-agent, localflow-recover"

# Persist ~/.local/bin on PATH for future shells if missing.
if [[ ":$PATH:" != *":$HOME/.local/bin:"* ]]; then
    case "$SHELL" in
        */zsh)
            echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.zshrc"
            ;;
        */bash)
            echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.bashrc"
            ;;
    esac
    warn "Added $HOME/.local/bin to your PATH. Run 'source ~/.bashrc' or 'source ~/.zshrc'."
fi

# --- Install native GPU shader pill binary (localflow-pill) ---
step "Installing native GPU shader pill (localflow-pill)..."
mkdir -p "$HOME/.local/bin"
PILL_DEST="$HOME/.local/bin/localflow-pill"
ARCH="$(uname -m)"
PILL_ASSET=""
if [ "$OS" = "linux" ] && [ "$ARCH" = "x86_64" ]; then
    PILL_ASSET="localflow-pill-linux-x86_64"
elif [ "$OS" = "macos" ] && [ "$ARCH" = "arm64" ]; then
    PILL_ASSET="localflow-pill-macos-arm64"
elif [ "$OS" = "macos" ] && [ "$ARCH" = "x86_64" ]; then
    PILL_ASSET="localflow-pill-macos-x86_64"
fi

PILL_READY=false
if [ -n "$PILL_ASSET" ]; then
    PILL_URL="https://github.com/jarmen423/localflow/releases/latest/download/${PILL_ASSET}"
    if curl -fsSL --connect-timeout 15 --max-time 60 "$PILL_URL" -o "${PILL_DEST}.tmp" 2>/dev/null; then
        if [ -s "${PILL_DEST}.tmp" ]; then
            mv "${PILL_DEST}.tmp" "$PILL_DEST"
            chmod +x "$PILL_DEST"
            PILL_READY=true
            ok "Installed prebuilt GPU shader pill: $PILL_DEST"
        else
            rm -f "${PILL_DEST}.tmp"
        fi
    else
        rm -f "${PILL_DEST}.tmp"
    fi
fi

if [ "$PILL_READY" = false ] && command -v cargo &>/dev/null && [ -f "$INSTALL_DIR/pill/Cargo.toml" ]; then
    warn "Prebuilt pill download unavailable; building locally with Cargo..."
    if (cd "$INSTALL_DIR/pill" && cargo build --release) && [ -f "$INSTALL_DIR/pill/target/release/localflow-pill" ]; then
        cp "$INSTALL_DIR/pill/target/release/localflow-pill" "$PILL_DEST"
        chmod +x "$PILL_DEST"
        PILL_READY=true
        ok "Built GPU shader pill locally: $PILL_DEST"
    else
        warn "Local pill build failed; falling back to basic Tkinter overlay."
    fi
fi
if [ "$PILL_READY" = false ]; then
    warn "GPU shader pill binary not installed (will fall back to basic Tkinter overlay)."
fi

# --- Register desktop app entries & app icon ---
step "Registering LocalFlow desktop application..."
if "$HOME/.local/bin/localflow-agent" --install-app 2>/dev/null || localflow-agent --install-app; then
    ok "Desktop app integration registered"
else
    warn "Could not register desktop entries automatically. Run: localflow-agent --install-app"
fi

# --- Anonymous install ping (no PII, fails silently) ---
curl -s "https://dictate.agentmemorylabs.com/api/install-ping?platform=${OS}" > /dev/null 2>&1 || true

# --- Summary ---
echo ""
echo "============================================"
echo -e "${GREEN}  Installation Complete!${NC}"
echo "============================================"
echo ""
echo "Start LocalFlow:"
echo -e "  ${CYAN}localflow${NC}             (or launch 'LocalFlow' from your app menu)"
echo "  Enable start at login: localflow-agent --autostart on"
echo ""
echo "Dictation hotkeys (hold to record, release to paste):"
echo "  Alt+L  - Raw dictation"
echo "  Alt+M  - AI formatting (outlines, lists)"
echo "  Alt+T  - Translate mode (speak any language -> English)"
echo "  Alt+A  - Voice agent (ask a question, web-search grounded answer)"
echo "  Alt+.  - Toggle dictation (press once to start, again to stop)"
echo "  Alt+J  - Format selected text"
echo "  Alt+N  - Cleanup selected text"
echo ""
echo "Highlight-to-Speech (TTS) & Pill:"
echo "  Alt+R       - Read highlighted text aloud"
echo "  Alt+P       - Pause / resume speech"
echo "  Alt+[ / ]   - Seek back / forward 1 second"
echo "  Alt+X       - Stop / skip speech"
echo -e "  ${CYAN}Customize pill colors: localflow-agent --color-picker${NC}"
echo ""
echo "Failed transcription recovery:"
echo -e "  ${CYAN}Open the Recovery Console:  localflow-recover${NC}"
echo "  List saved recordings:      localflow-agent --list-failed-recordings"
echo "  Retry the newest:           localflow-agent --retry-latest-failed"
echo "  Saved recordings folder:    $HOME/.localflow/failed-recordings"
echo "  Default retention: 72 hours"
echo ""
echo "Updates:"
echo "  cd $INSTALL_DIR && git pull && uv tool install --editable --force ."
echo ""
warn "On first run, enter your Groq API key if prompted."
echo ""

# First-run detection: if ~/.localflow/config.json has no api_key, offer
# to run the setup wizard. This is much friendlier than dropping the user
# straight into the background agent which would silently fail to transcribe.
ConfigPath="$HOME/.localflow/config.json"
HasApiKey=false
if [ -f "$ConfigPath" ]; then
    if grep -q '"api_key"' "$ConfigPath" 2>/dev/null; then
        HasApiKey=true
    fi
fi
if [ "$HasApiKey" = false ]; then
    if [ -t 0 ]; then
        step "First-run setup detected — launching the setup wizard..."
        echo "  (The wizard will save your Groq API key and validate the install.)"
        echo ""
        localflow-agent --setup || warn "Setup wizard failed. You can re-run it any time with: localflow-agent --setup"
    elif [ -c /dev/tty ] && (true </dev/tty) 2>/dev/null; then
        step "First-run setup detected — launching the setup wizard..."
        echo "  (The wizard will save your Groq API key and validate the install.)"
        echo ""
        localflow-agent --setup </dev/tty || warn "Setup wizard failed. You can re-run it any time with: localflow-agent --setup"
    else
        warn "No Groq API key found yet. Run 'localflow-agent --setup' in an interactive terminal to configure it."
    fi
fi
echo ""
