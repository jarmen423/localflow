# LocalFlow

System-wide AI dictation, highlight-to-speech (Read Aloud), and a ~15 MB native Rust WebGPU Liquid Glass pill — 100% free and open source.

- **Native GPU Pill (`localflow-pill`)** — Standalone Rust `wgpu` / WGSL overlay (~15 MB RAM on DX12, Vulkan, and Metal) with 4-ribbon Harmonic Ribbon optics, compact boot vortex, emerald ready chime, and live hover TTS timeline scrubber.
- **Lightning-Fast Dictation** — Whisper transcription at ~50× real-time speed via BYOK cloud (Groq + Cerebras), LAN server, or 100% local mode.
- **Highlight-to-Speech (`Alt+R`)** — Select any text to hear it read aloud cleanly, with `Alt+Space` pause, `Alt+[/]` 1-second seek, and hover scrubbing on the pill.
- **Native Desktop App & System Tray** — Windowless `localflow` GUI launcher with Start Menu shortcuts (Windows), `.desktop` launchers (Linux), LaunchAgent (macOS), and auto-mute while recording.
- **Zero-RAM Localhost Tools** — Live 4-ribbon color customizer (`--color-picker`) and Recovery Console (`localflow-recover`) with one-click **Copy audio path** and **Open in Explorer**.

---

## Desktop App Install or Update

Normal users do not need to run a local web server or install Rust. The one-line installer installs the agent as a [uv](https://docs.astral.sh/uv/)-managed tool, downloads the prebuilt `localflow-pill` binary from GitHub Releases, and registers your OS Start Menu / desktop launcher shortcuts.

### Windows (PowerShell)

```powershell
irm https://dictate.agentmemorylabs.com/api/download?platform=windows | iex
```

### macOS

```bash
curl -fsSL "https://dictate.agentmemorylabs.com/api/download?platform=macos" | bash
```

### Linux

```bash
curl -fsSL "https://dictate.agentmemorylabs.com/api/download?platform=linux" | bash
```

Launch **LocalFlow** from your Start Menu / app launcher, or from any terminal:

```bash
localflow                        # Windowless GUI app + system tray
localflow-agent --setup          # Interactive first-run setup (Groq API key)
localflow-agent --color-picker   # Localhost 4-ribbon pill color customizer
localflow-recover                # Recovery Console (Copy audio path / Open in Explorer)
localflow-agent --diag           # Verify dependencies, audio input & pill binary
localflow-agent --stop           # Graceful shutdown
```

To **update** later, re-run the installer above (it runs `git pull`, updates the `uv` tool, and refreshes the prebuilt `localflow-pill` binary).

---

## Global Hotkeys

| Shortcut | Mode | Description |
|----------|------|-------------|
| `Alt+L` | Raw Dictation | Hold to speak, release to paste fastest Whisper output |
| `Alt+.` | Toggle Dictation | Tap once to record, tap again to paste (great for mouse side buttons) |
| `Alt+M` | Outline / Format | Speak structure — Cerebras formats bullets, lists & paragraphs |
| `Alt+T` | Translation Toggle | Speak any language, paste natural English at cursor |
| `Alt+R` | Read Selection Aloud | Clean highlighted text and play TTS with hover timeline scrubber |
| `Alt+Space` | Pause / Resume TTS | Pause or resume Read Aloud (`Alt+[` / `Alt+]` seek ±1s) |
| `Alt+J` | Format Selection | Reformat highlighted text into Markdown, JSON, JSONL, or CSV |
| `Alt+N` | Cleanup Selection | Repair punctuation, spelling & spoken punctuation words |
| `Alt+A` | Voice Agent | Ask a question aloud, paste a web-grounded answer |

All hotkeys normalize Left Alt, Right Alt, AltGr, and OEM VK codes cleanly and are configurable in `~/.localflow/config.json` or `.env`.

---

## Architecture

Everything that ships to users lives in this monorepo and auto-deploys to Vercel on push to `main`:

| Component | Purpose | Location | Live URL / Artifact |
|-----------|---------|----------|---------------------|
| **WebGPU Landing & Docs** | Multi-pass HDR WebGPU stage, Lenis + GSAP scroll, setup & download pages | `src/app/`, `src/components/landing/`, `public/shaders/` | `dictate.agentmemorylabs.com` |
| **Web Dictation UI** | In-browser recorder & optional account dashboard | `src/app/dashboard/page.tsx` | `dictate.agentmemorylabs.com/dashboard` |
| **Hosted API** | Whisper STT, Cerebras/Groq/Ollama refinement, voice agent, install script route | `src/app/api/**/route.ts` | `dictate.agentmemorylabs.com/api/...` |
| **Native GPU Pill** | Standalone Rust `wgpu` / WGSL Liquid Glass capsule & hover scrubber | `pill/src/` | GitHub Releases (`localflow-pill-*`) |
| **Desktop Agent** | Windowless GUI app, system tray, global hotkeys, TTS, recovery console | `agent/localflow_agent/` | Installed via `uv` (`localflow`, `localflow-agent`, `localflow-recover`) |
| **Installer Scripts** | Zero-compile installers for Windows, macOS & Linux | `scripts/install-agent.ps1`, `scripts/install-agent.sh` | Served via `/api/download` |

### Processing Modes

| Mode | Description | Speed | Privacy |
|------|-------------|-------|---------|
| **Cloud (`cloud`)** | BYOK Groq Whisper + Cerebras / Groq LLM | Fastest (~50× RT) | Key travels per request, zero retention |
| **Networked-Local (`networked-local`)** | Self-hosted LAN Whisper + Ollama servers | Fast | Stays on your LAN |
| **Local (`local`)** | Everything runs on-device | Hardware dependent | 100% offline |

---

## Local Development

```bash
# 1. Install web dependencies & start Next.js dev server
npm install
npm run dev

# 2. Install desktop agent in editable mode
uv tool install --editable --force .

# 3. Run Python agent unit tests
python -m unittest discover -s agent/tests -p "test_*.py" -v

# 4. (Optional) Build the native Rust GPU pill from source
cd pill && cargo build --release && cargo test
```

See [`.env.example`](.env.example), [`CHANGELOG.md`](CHANGELOG.md), [`AGENTS.md`](AGENTS.md), and [`agent/README.md`](agent/README.md) for full configuration and developer docs.

---

## License

MIT
