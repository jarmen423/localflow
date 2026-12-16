"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { ArrowRight, ArrowUpRight, Check, Copy, Terminal } from "lucide-react";

type Platform = "windows" | "macos" | "linux";

const INSTALLERS: Record<
  Platform,
  { label: string; shell: string; command: string; launchHint: string }
> = {
  windows: {
    label: "Windows",
    shell: "PowerShell",
    command: "irm https://dictate.agentmemorylabs.com/api/download?platform=windows | iex",
    launchHint: "Installs Start Menu shortcuts + prebuilt localflow-pill.exe (DX12 / Vulkan).",
  },
  macos: {
    label: "macOS",
    shell: "Terminal",
    command: "curl -fsSL https://dictate.agentmemorylabs.com/api/download?platform=macos | bash",
    launchHint: "Installs LaunchAgent + prebuilt Apple Silicon localflow-pill (Metal).",
  },
  linux: {
    label: "Linux",
    shell: "Bash",
    command: "curl -fsSL https://dictate.agentmemorylabs.com/api/download?platform=linux | bash",
    launchHint: "Installs .desktop app entries, 256px icon + prebuilt localflow-pill (Vulkan / Wayland / X11).",
  },
};

const LOCAL_FEATURES = [
  "Full native desktop app + system tray (Windows / macOS / Linux)",
  "Prebuilt Rust wgpu Liquid Glass pill (~15 MB RAM)",
  "All 9 global hotkeys including Alt+. toggle & Alt+R Read Aloud",
  "Auto-mute system audio while recording + Recovery Console",
  "Live localhost ribbon color customizer (--color-picker)",
  "BYOK Groq/Cerebras cloud, LAN server, or 100% offline local mode",
];

const ACCOUNT_FEATURES = [
  "Web dictation dashboard at dictate.agentmemorylabs.com/dashboard",
  "Cross-device cloud transcript history",
  "Custom AI refinement & formatting presets",
  "Word count & dictation usage stats",
  "Export transcripts (Markdown, TXT)",
  "Still 100% free — no credit card required",
];

export default function CTASections({
  user,
}: {
  user: { name: string | null; email: string } | null;
}) {
  const [platform, setPlatform] = useState<Platform>("windows");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    const ua = navigator.userAgent.toLowerCase();
    if (ua.includes("win")) setPlatform("windows");
    else if (ua.includes("mac")) setPlatform("macos");
    else setPlatform("linux");
  }, []);

  const current = INSTALLERS[platform];

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(current.command);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard restrictions
    }
  };

  return (
    <>
      {/* 04 // INSTALL */}
      <section id="install" className="py-24 sm:py-32 border-t border-white/[0.07]">
        <div className="mx-auto max-w-[1160px] px-5 sm:px-8">
          <div className="lf-chapter-head mb-10">
            <span className="text-[#34d399]">04</span>
            <span>Install v1.1.0</span>
            <span className="lf-chapter-rule" data-rule />
          </div>

          <div data-reveal className="max-w-3xl">
            <h2 className="text-[clamp(28px,3.8vw,46px)] font-semibold tracking-[-0.032em] leading-[1.06] text-[#f3f5f8]">
              One command. Zero signup.
            </h2>
            <p className="mt-3 text-[15.5px] text-[#838a98]">
              Paste into {current.shell} to install or update LocalFlow. Pulls the prebuilt GPU pill binary automatically from GitHub Releases.
            </p>
          </div>

          {/* Installer console */}
          <div data-reveal className="mt-8 lf-panel p-5 sm:p-7">
            <div className="flex flex-wrap items-center justify-between gap-3 pb-4 mb-5 border-b border-white/[0.08]">
              <div className="inline-flex gap-1 p-1 rounded-md bg-[#08090c] border border-white/[0.08]">
                {(Object.keys(INSTALLERS) as Platform[]).map((p) => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => {
                      setPlatform(p);
                      setCopied(false);
                    }}
                    className={`px-3 py-1 rounded font-mono text-[12px] transition-colors ${
                      platform === p
                        ? "bg-white/[0.12] text-[#f3f5f8]"
                        : "text-[#838a98] hover:text-[#d5dbe6]"
                    }`}
                  >
                    {INSTALLERS[p].label}
                  </button>
                ))}
              </div>
              <a
                href={`/api/download?platform=${platform}`}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-mono text-[11.5px] text-[#838a98] hover:text-[#f3f5f8] transition-colors"
              >
                Inspect script
                <ArrowUpRight className="h-3.5 w-3.5" />
              </a>
            </div>

            <div className="flex flex-col sm:flex-row sm:items-center gap-3 p-4 rounded-md bg-[#08090c] border border-white/[0.09] font-mono text-[13px]">
              <div className="flex items-start gap-2.5 flex-1 min-w-0">
                <Terminal className="h-4 w-4 text-[#34d399] shrink-0 mt-0.5" />
                <code className="text-[#f3f5f8] break-all">{current.command}</code>
              </div>
              <button
                type="button"
                onClick={handleCopy}
                className="inline-flex items-center justify-center gap-1.5 h-8 px-3.5 rounded bg-[#f3f5f8] hover:bg-white text-[#08090c] text-[12px] font-medium shrink-0 transition-colors"
              >
                {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                {copied ? "Copied" : "Copy"}
              </button>
            </div>

            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 text-[12.5px] text-[#838a98]">
              <span>{current.launchHint}</span>
              <Link
                href="/setup"
                className="inline-flex items-center gap-1 text-[#22d3ee] hover:underline font-mono text-[12px]"
              >
                BYOK Groq key setup
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </div>

          {/* Local-first vs Optional Free Account */}
          <div data-stagger-group className="mt-10 grid md:grid-cols-2 border border-white/[0.08]">
            <div
              data-stagger-item
              className="p-6 sm:p-8 bg-[#0e1015]/70 backdrop-blur-md md:border-r border-b md:border-b-0 border-white/[0.08]"
            >
              <div className="flex items-baseline justify-between mb-6">
                <div>
                  <div className="font-mono text-[11px] uppercase tracking-[0.12em] text-[#34d399] mb-1">
                    Recommended
                  </div>
                  <h3 className="text-[19px] font-medium text-[#f3f5f8]">Desktop App — No Account</h3>
                </div>
                <span className="font-mono text-[20px] text-[#f3f5f8]">$0</span>
              </div>
              <ul className="space-y-3 text-[14px] text-[#b8bec9]">
                {LOCAL_FEATURES.map((item) => (
                  <li key={item} className="flex items-start gap-2.5">
                    <Check className="h-4 w-4 text-[#34d399] shrink-0 mt-0.5" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
              <div className="mt-7 pt-5 border-t border-white/[0.08]">
                <Link
                  href="/download"
                  className="inline-flex items-center gap-2 text-[13.5px] font-medium text-[#f3f5f8] hover:text-[#22d3ee] transition-colors"
                >
                  Open full download page
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </div>

            <div data-stagger-item className="p-6 sm:p-8 bg-[#0e1015]/50 backdrop-blur-md">
              <div className="flex items-baseline justify-between mb-6">
                <div>
                  <div className="font-mono text-[11px] uppercase tracking-[0.12em] text-[#838a98] mb-1">
                    Optional
                  </div>
                  <h3 className="text-[19px] font-medium text-[#f3f5f8]">Free Web Account</h3>
                </div>
                <span className="font-mono text-[20px] text-[#f3f5f8]">$0</span>
              </div>
              <ul className="space-y-3 text-[14px] text-[#838a98]">
                {ACCOUNT_FEATURES.map((item) => (
                  <li key={item} className="flex items-start gap-2.5">
                    <Check className="h-4 w-4 text-[#22d3ee] shrink-0 mt-0.5" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
              <div className="mt-7 pt-5 border-t border-white/[0.08]">
                {user ? (
                  <Link
                    href="/dashboard"
                    className="inline-flex items-center gap-2 text-[13.5px] font-medium text-[#22d3ee] hover:underline"
                  >
                    Open Web Dashboard
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                ) : (
                  <Link
                    href="/signup"
                    className="inline-flex items-center gap-2 text-[13.5px] font-medium text-[#22d3ee] hover:underline"
                  >
                    Create free account
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                )}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Quiet Agent Memory Labs attribution strip */}
      <section className="py-16 sm:py-20 border-t border-white/[0.07]">
        <div className="mx-auto max-w-[1160px] px-5 sm:px-8">
          <div
            data-reveal
            className="lf-panel p-6 sm:p-8 flex flex-col md:flex-row md:items-center justify-between gap-6"
          >
            <div className="max-w-xl">
              <div className="font-mono text-[11px] uppercase tracking-[0.12em] text-[#838a98] mb-2">
                Built by Agent Memory Labs
              </div>
              <h3 className="text-[20px] sm:text-[22px] font-medium tracking-[-0.02em] text-[#f3f5f8]">
                Persistent memory &amp; knowledge graphs for AI agents.
              </h3>
              <p className="mt-2 text-[14.5px] text-[#838a98]">
                LocalFlow is a free open-source tool from the team building hosted vector memory and long-term recall infrastructure for production agents.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3 shrink-0">
              <a
                href="https://agentmemorylabs.com"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 h-10 px-4 rounded-md border border-white/[0.14] hover:border-white/[0.3] bg-white/[0.04] text-[13.5px] font-medium text-[#f3f5f8] transition-colors"
              >
                agentmemorylabs.com
                <ArrowUpRight className="h-3.5 w-3.5 text-[#838a98]" />
              </a>
              <a
                href="https://github.com/jarmen423/localflow"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 h-10 px-4 rounded-md border border-white/[0.08] hover:border-white/[0.2] text-[13.5px] text-[#b8bec9] hover:text-[#f3f5f8] transition-colors"
              >
                Source on GitHub
                <ArrowUpRight className="h-3.5 w-3.5 text-[#838a98]" />
              </a>
            </div>
          </div>
        </div>
      </section>
    </>
  );
}
