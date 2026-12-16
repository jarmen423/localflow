"use client";

import {
  AudioLines,
  Keyboard,
  VolumeX,
  AppWindow,
  Sliders,
  Shield,
  Mic,
  Volume2,
  Check,
  Terminal,
} from "lucide-react";

const CAPABILITIES = [
  {
    index: "01",
    icon: AudioLines,
    accent: "#22d3ee",
    title: "Native Rust WebGPU Pill",
    description:
      "A standalone wgpu / WGSL overlay (~15 MB RAM on DX12, Vulkan, and Metal). Four-ribbon Harmonic Ribbon optics, compact boot vortex, and emerald ready chime — zero Electron bloat.",
  },
  {
    index: "02",
    icon: Volume2,
    accent: "#34d399",
    title: "Highlight-to-Speech (Read Aloud)",
    description:
      "Select text anywhere and press Alt+R. Strips code fences and markdown into natural speech, with Alt+Space pause, Alt+[/] 1-second seek, and a hover timeline scrubber on the pill.",
  },
  {
    index: "03",
    icon: Keyboard,
    accent: "#ff9e2c",
    title: "Global Hotkeys + Mouse Toggle",
    description:
      "Hold Alt+L for raw dictation, tap Alt+. (or a mapped Logitech mouse side button) for hands-free toggle, Alt+M for structured outlines, Alt+T for live translation, and Alt+J / Alt+N for selection editing.",
  },
  {
    index: "04",
    icon: VolumeX,
    accent: "#ff3b6b",
    title: "Auto-Mute While Recording",
    description:
      "Temporarily mutes music, videos, and browser tabs on Windows the moment you press your dictation hotkey, then restores your exact previous mute state on release.",
  },
  {
    index: "05",
    icon: AppWindow,
    accent: "#a78bfa",
    title: "Real Native Desktop App",
    description:
      "Installs cleanly as a windowless GUI launcher (localflow) into Windows Start Menu, Linux .desktop launchers with 256px icon, and macOS LaunchAgent — with system tray and optional start-on-login.",
  },
  {
    index: "06",
    icon: Sliders,
    accent: "#38bdf8",
    title: "Zero-RAM Localhost Tools & Recovery",
    description:
      "Tune all four ribbon colors live (--color-picker) or open the Recovery Console (localflow-recover) with one-click Copy audio path, Open in Explorer, and offline transcript copy — 0 MB RAM when closed.",
  },
];

const HOTKEYS = [
  { keys: ["Alt", "L"], label: "Raw Dictation", desc: "Hold to speak, release to paste fastest Whisper output" },
  { keys: ["Alt", "."], label: "Toggle Dictation", desc: "Tap once to record, tap again to paste (mouse-button friendly)" },
  { keys: ["Alt", "M"], label: "Outline / Format", desc: "Speak structure — Cerebras formats lists, bullets & paragraphs" },
  { keys: ["Alt", "T"], label: "Translation Toggle", desc: "Speak any language, paste natural English at your cursor" },
  { keys: ["Alt", "R"], label: "Read Selection Aloud", desc: "Clean highlighted text for speech and play with hover scrubber" },
  { keys: ["Alt", "Space"], label: "Pause / Resume TTS", desc: "Instant playback pause · Alt+[ / Alt+] seek 1s back or forward" },
  { keys: ["Alt", "J"], label: "Format Selection", desc: "Reformat highlighted text into Markdown, JSON, JSONL, or CSV" },
  { keys: ["Alt", "N"], label: "Cleanup Selection", desc: "Repair punctuation, spelling & spoken punctuation words" },
  { keys: ["Alt", "A"], label: "Voice Agent", desc: "Ask a question aloud and paste a grounded answer at cursor" },
];

const WORKFLOW_STEPS = [
  {
    num: "01",
    title: "Install in one line",
    detail:
      "Clones the agent into a uv-managed tool, downloads the prebuilt localflow-pill binary for your OS (no Rust compiler needed), and registers Start Menu / desktop shortcuts.",
  },
  {
    num: "02",
    title: "Launch from Start Menu or Tray",
    detail:
      "Open LocalFlow with zero terminal window. A compact optical vortex morphs into an emerald phosphor bloom with a ready chime, then stays invisible until you trigger a hotkey.",
  },
  {
    num: "03",
    title: "Speak or highlight anywhere",
    detail:
      "Dictate straight to your cursor in VS Code, browsers, Slack, or terminals — or highlight text and press Alt+R to listen with hoverable timeline controls.",
  },
];

export default function FeatureShowcase() {
  return (
    <>
      {/* 01 // CAPABILITIES */}
      <section id="capabilities" className="py-24 sm:py-32">
        <div className="mx-auto max-w-[1160px] px-5 sm:px-8">
          <div className="lf-chapter-head mb-10">
            <span className="text-[#22d3ee]">01</span>
            <span>Capabilities</span>
            <span className="lf-chapter-rule" data-rule />
          </div>

          <div data-reveal className="max-w-2xl mb-14">
            <h2 className="text-[clamp(28px,3.6vw,44px)] font-semibold tracking-[-0.03em] leading-[1.08] text-[#f3f5f8] [text-wrap:balance]">
              Built like an instrument, not an Electron wrapper.
            </h2>
            <p className="mt-4 text-[16px] leading-[1.6] text-[#838a98]">
              Every part of LocalFlow keeps latency low and memory light — from the native WGSL overlay to browser-served localhost settings that take 0&nbsp;MB when closed.
            </p>
          </div>

          <div
            data-stagger-group
            className="grid md:grid-cols-2 lg:grid-cols-3 border-t border-l border-white/[0.08]"
          >
            {CAPABILITIES.map((cap) => (
              <div
                key={cap.title}
                data-stagger-item
                className="group p-6 sm:p-7 border-r border-b border-white/[0.08] bg-[#0e1015]/68 backdrop-blur-md hover:bg-[#13161e]/82 transition-colors"
              >
                <div className="flex items-center justify-between mb-6">
                  <div
                    className="flex h-9 w-9 items-center justify-center rounded-md border border-white/[0.09] bg-white/[0.03]"
                    style={{ color: cap.accent }}
                  >
                    <cap.icon className="h-4 w-4" />
                  </div>
                  <span className="font-mono text-[11px] text-[#565d6b]">{cap.index}</span>
                </div>
                <h3 className="text-[16.5px] font-medium tracking-[-0.015em] text-[#f3f5f8] mb-2">
                  {cap.title}
                </h3>
                <p className="text-[14px] leading-[1.6] text-[#838a98]">{cap.description}</p>
              </div>
            ))}
          </div>

          {/* Processing modes strip */}
          <div
            data-reveal
            className="mt-6 flex flex-wrap items-center justify-between gap-4 px-5 py-4 border border-white/[0.08] bg-[#0e1015]/60 backdrop-blur-md text-[13px]"
          >
            <div className="flex items-center gap-2.5 text-[#f3f5f8]">
              <Shield className="h-4 w-4 text-[#34d399]" />
              <span className="font-medium">Three processing backends:</span>
            </div>
            <div className="flex flex-wrap gap-x-6 gap-y-1.5 font-mono text-[12px] text-[#838a98]">
              <span>
                <strong className="text-[#f3f5f8]">cloud</strong> · Groq Whisper + Cerebras BYOK
              </span>
              <span>
                <strong className="text-[#f3f5f8]">networked-local</strong> · LAN Whisper + Ollama
              </span>
              <span>
                <strong className="text-[#f3f5f8]">local</strong> · 100% offline on-device
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* 02 // HOTKEYS */}
      <section id="hotkeys" className="py-24 sm:py-32 border-t border-white/[0.07]">
        <div className="mx-auto max-w-[1160px] px-5 sm:px-8">
          <div className="lf-chapter-head mb-10">
            <span className="text-[#ff9e2c]">02</span>
            <span>Global Hotkeys &amp; CLI</span>
            <span className="lf-chapter-rule" data-rule />
          </div>

          <div className="grid lg:grid-cols-12 gap-10 lg:gap-12 items-start">
            {/* Left: Complete v1.1.0 hotkey reference */}
            <div className="lg:col-span-7">
              <div data-reveal className="mb-8">
                <h2 className="text-[clamp(28px,3.4vw,42px)] font-semibold tracking-[-0.03em] leading-[1.08] text-[#f3f5f8]">
                  Every shortcut works in every window.
                </h2>
                <p className="mt-3 text-[15.5px] text-[#838a98]">
                  Modifier normalization handles Left Alt, Right Alt, AltGr, and remapped mouse buttons cleanly without leaking keystrokes into terminals.
                </p>
              </div>

              <div
                data-stagger-group
                className="border border-white/[0.08] bg-[#0e1015]/70 backdrop-blur-md divide-y divide-white/[0.07]"
              >
                {HOTKEYS.map((h) => (
                  <div
                    key={h.label}
                    data-stagger-item
                    className="flex flex-col sm:flex-row sm:items-center gap-2 sm:gap-4 px-4 py-3.5 hover:bg-white/[0.025] transition-colors"
                  >
                    <div className="flex items-center gap-1 sm:w-[132px] shrink-0">
                      {h.keys.map((k, i) => (
                        <span key={k} className="inline-flex items-center gap-1">
                          <kbd className="lf-kbd">{k}</kbd>
                          {i < h.keys.length - 1 && (
                            <span className="text-[11px] text-[#565d6b]">+</span>
                          )}
                        </span>
                      ))}
                    </div>
                    <div className="min-w-0 flex-1">
                      <span className="text-[14px] font-medium text-[#f3f5f8]">{h.label}</span>
                      <span className="mx-2 text-white/20 hidden sm:inline">·</span>
                      <span className="block sm:inline text-[13px] text-[#838a98]">{h.desc}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Right: Live dual-direction trace + CLI commands */}
            <div className="lg:col-span-5 space-y-5 lg:pt-20">
              <div data-reveal className="lf-panel p-5 sm:p-6">
                <div className="flex items-center justify-between pb-3.5 mb-4 border-b border-white/[0.08]">
                  <span className="font-mono text-[11px] uppercase tracking-[0.12em] text-[#838a98]">
                    Pipeline Trace
                  </span>
                  <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-[#34d399]">
                    <span className="h-1.5 w-1.5 rounded-full bg-[#34d399]" />
                    System Tray Active
                  </span>
                </div>

                {/* Voice In */}
                <div className="space-y-3">
                  <div className="flex items-center gap-2.5 text-[13px]">
                    <Mic className="h-3.5 w-3.5 text-[#ff9e2c]" />
                    <span className="font-medium text-[#f3f5f8]">Voice In</span>
                    <span className="font-mono text-[11px] text-[#838a98] ml-auto">Alt+M · 0.5s</span>
                  </div>
                  <div className="px-3.5 py-2.5 bg-white/[0.025] border border-white/[0.06] text-[13px] text-[#838a98] italic">
                    &ldquo;First, refactor the auth module. Second, add OAuth support. Third, run the test suite.&rdquo;
                  </div>
                  <div className="px-3.5 py-2.5 bg-[#08090c]/80 border border-white/[0.08] font-mono text-[12.5px] text-[#f3f5f8] space-y-0.5">
                    <div className="flex items-center gap-2 text-[11px] text-[#34d399] mb-1">
                      <Check className="h-3 w-3" /> Pasted at cursor
                    </div>
                    <div>1. Refactor the auth module</div>
                    <div>2. Add OAuth support</div>
                    <div>3. Run the test suite</div>
                  </div>
                </div>

                {/* Voice Out */}
                <div className="mt-5 pt-5 border-t border-white/[0.08] space-y-3">
                  <div className="flex items-center gap-2.5 text-[13px]">
                    <Volume2 className="h-3.5 w-3.5 text-[#22d3ee]" />
                    <span className="font-medium text-[#f3f5f8]">Voice Out</span>
                    <span className="font-mono text-[11px] text-[#838a98] ml-auto">Select + Alt+R</span>
                  </div>
                  <div className="px-3.5 py-2.5 bg-[#08090c]/80 border border-white/[0.08] text-[12.5px] text-[#b8bec9] leading-relaxed">
                    Strips markdown, URLs, and code fences → speaks natural prose while the pill morphs into a hoverable timeline scrubber.
                  </div>
                </div>
              </div>

              {/* Localhost CLI tools */}
              <div data-reveal className="lf-panel p-5 sm:p-6">
                <div className="flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.12em] text-[#838a98] mb-3.5">
                  <Terminal className="h-3.5 w-3.5 text-[#22d3ee]" />
                  <span>Localhost &amp; CLI Utilities</span>
                </div>
                <div className="space-y-2.5 font-mono text-[12px]">
                  {[
                    { cmd: "localflow", note: "Launch windowless GUI app + tray" },
                    { cmd: "localflow-recover", note: "Recovery Console (copy path / Explorer)" },
                    { cmd: "localflow-agent --color-picker", note: "Live 4-ribbon chord customizer" },
                    { cmd: "localflow-agent --diag", note: "Verify deps, mic, pill & autostart" },
                    { cmd: "localflow-agent --stop", note: "Graceful shutdown (no ghost tray)" },
                  ].map((item) => (
                    <div
                      key={item.cmd}
                      className="flex flex-col gap-0.5 py-2 border-b border-white/[0.05] last:border-0"
                    >
                      <code className="text-[#f3f5f8] whitespace-nowrap">{item.cmd}</code>
                      <span className="font-sans text-[12.5px] text-[#838a98]">{item.note}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 03 // WORKFLOW */}
      <section id="workflow" className="py-24 sm:py-32 border-t border-white/[0.07]">
        <div className="mx-auto max-w-[1160px] px-5 sm:px-8">
          <div className="lf-chapter-head mb-10">
            <span className="text-[#34d399]">03</span>
            <span>Workflow</span>
            <span className="lf-chapter-rule" data-rule />
          </div>

          <div data-reveal className="max-w-2xl mb-14">
            <h2 className="text-[clamp(28px,3.6vw,44px)] font-semibold tracking-[-0.03em] leading-[1.08] text-[#f3f5f8]">
              Up and running in under sixty seconds.
            </h2>
            <p className="mt-3 text-[15.5px] text-[#838a98]">
              Prebuilt GPU pill binaries ship via GitHub Releases — no Rust toolchain, no local web server, no background Electron runtime.
            </p>
          </div>

          <div className="relative">
            {/* Scroll-scrubbed hairline progress bar on desktop */}
            <div className="hidden md:block absolute top-5 left-0 right-0 h-px bg-white/[0.08]">
              <div
                id="workflow-progress-line"
                className="h-full bg-gradient-to-r from-[#ff9e2c] via-[#22d3ee] to-[#34d399] origin-left"
              />
            </div>

            <div data-stagger-group className="grid md:grid-cols-3 gap-8 md:gap-10">
              {WORKFLOW_STEPS.map((step) => (
                <div key={step.num} data-stagger-item className="relative pt-2 md:pt-10">
                  <div className="inline-flex items-center justify-center h-8 px-2.5 font-mono text-[11.5px] text-[#f3f5f8] bg-[#0e1015] border border-white/[0.14] rounded mb-5 md:absolute md:top-1 md:left-0">
                    {step.num}
                  </div>
                  <h3 className="text-[18px] font-medium tracking-[-0.015em] text-[#f3f5f8] md:mt-5 mb-2.5">
                    {step.title}
                  </h3>
                  <p className="text-[14.5px] leading-[1.6] text-[#838a98]">{step.detail}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>
    </>
  );
}
