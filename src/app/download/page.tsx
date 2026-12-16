"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import {
  Copy,
  Check,
  Terminal,
  Monitor,
  Apple,
  TerminalSquare,
  ArrowLeft,
  ArrowUpRight,
} from "lucide-react";
import { LocalFlowMark } from "@/components/landing/brand-mark";

type Platform = "windows" | "macos" | "linux";

const PLATFORM_CONFIG: Record<
  Platform,
  {
    label: string;
    icon: React.ElementType;
    shellHint: string;
    command: string;
    pillNote: string;
  }
> = {
  windows: {
    label: "Windows",
    icon: Monitor,
    shellHint: "Open PowerShell (press Win + X → Terminal or PowerShell)",
    command: "irm https://dictate.agentmemorylabs.com/api/download?platform=windows | iex",
    pillNote: "Downloads prebuilt localflow-pill.exe (DX12 / Vulkan) and installs Start Menu shortcuts.",
  },
  macos: {
    label: "macOS",
    icon: Apple,
    shellHint: "Open Terminal (Cmd + Space → type Terminal → Enter)",
    command: "curl -fsSL https://dictate.agentmemorylabs.com/api/download?platform=macos | bash",
    pillNote: "Downloads prebuilt Apple Silicon localflow-pill (Metal) and configures LaunchAgent.",
  },
  linux: {
    label: "Linux",
    icon: TerminalSquare,
    shellHint: "Open your terminal (Bash / Zsh)",
    command: "curl -fsSL https://dictate.agentmemorylabs.com/api/download?platform=linux | bash",
    pillNote: "Downloads prebuilt localflow-pill (Vulkan / Wayland / X11) and installs .desktop launchers + 256px icon.",
  },
};

function detectPlatform(): Platform {
  const ua = navigator.userAgent.toLowerCase();
  if (ua.includes("win")) return "windows";
  if (ua.includes("mac")) return "macos";
  return "linux";
}

export default function DownloadPage() {
  const [platform, setPlatform] = useState<Platform>("windows");
  const [copied, setCopied] = useState(false);
  const [user, setUser] = useState<{ name: string | null; email: string } | null>(null);

  useEffect(() => {
    fetch("/api/auth/me", { credentials: "include" })
      .then((r) => r.json())
      .then((data) => {
        if (data.success) setUser(data.user);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    setPlatform(detectPlatform());
  }, []);

  const copyCommand = async () => {
    await navigator.clipboard.writeText(PLATFORM_CONFIG[platform].command);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const config = PLATFORM_CONFIG[platform];

  return (
    <div className="min-h-screen bg-[#08090c] text-[#b8bec9] flex flex-col">
      <header className="border-b border-white/[0.08] bg-[#08090c]/85 backdrop-blur-xl">
        <div className="mx-auto max-w-[920px] h-14 px-5 sm:px-8 flex items-center justify-between">
          <Link href="/" className="flex items-center gap-2.5 text-[#f3f5f8]">
            <LocalFlowMark className="h-5 w-5" />
            <span className="text-[15px] font-semibold tracking-[-0.02em]">LocalFlow</span>
          </Link>
          <div className="flex items-center gap-4 text-[13px]">
            <Link href="/setup" className="text-[#838a98] hover:text-[#f3f5f8] transition-colors">
              Setup Guide
            </Link>
            {user ? (
              <Link href="/dashboard" className="text-[#f3f5f8] hover:text-[#22d3ee] transition-colors">
                Dashboard
              </Link>
            ) : (
              <Link href="/signup" className="text-[#f3f5f8] hover:text-[#22d3ee] transition-colors">
                Sign up free
              </Link>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1 flex items-center justify-center px-5 py-16 sm:py-24">
        <div className="w-full max-w-[640px]">
          <div className="mb-8">
            <div className="lf-slate mb-4">
              <span className="text-[#34d399]">v1.1.0</span>
              <span>Prebuilt Rust wgpu Pill</span>
              <span>No signup required</span>
            </div>
            <h1 className="text-[clamp(30px,4.2vw,44px)] font-semibold tracking-[-0.032em] leading-[1.08] text-[#f3f5f8]">
              Install LocalFlow
            </h1>
            <p className="mt-2.5 text-[15.5px] text-[#838a98]">
              One command installs or updates the native desktop app, prebuilt GPU pill, and system tray launcher on {config.label}.
            </p>
          </div>

          {/* Platform selector */}
          <div className="inline-flex gap-1 p-1 rounded-md bg-[#0e1015] border border-white/[0.08] mb-5">
            {(Object.keys(PLATFORM_CONFIG) as Platform[]).map((p) => {
              const PIcon = PLATFORM_CONFIG[p].icon;
              return (
                <button
                  key={p}
                  type="button"
                  onClick={() => {
                    setPlatform(p);
                    setCopied(false);
                  }}
                  className={`inline-flex items-center gap-2 px-3.5 py-1.5 rounded font-mono text-[12px] transition-colors ${
                    platform === p
                      ? "bg-white/[0.12] text-[#f3f5f8]"
                      : "text-[#838a98] hover:text-[#d5dbe6]"
                  }`}
                >
                  <PIcon className="h-3.5 w-3.5" />
                  {PLATFORM_CONFIG[p].label}
                </button>
              );
            })}
          </div>

          {/* Command panel */}
          <div className="lf-panel p-4 sm:p-5 mb-6">
            <div className="flex flex-col sm:flex-row sm:items-center gap-3 p-3.5 rounded-md bg-[#08090c] border border-white/[0.09] font-mono text-[13px]">
              <div className="flex items-start gap-2.5 flex-1 min-w-0">
                <Terminal className="h-4 w-4 text-[#34d399] shrink-0 mt-0.5" />
                <code className="text-[#f3f5f8] break-all">{config.command}</code>
              </div>
              <button
                type="button"
                onClick={copyCommand}
                className="inline-flex items-center justify-center gap-1.5 h-8 px-3.5 rounded bg-[#f3f5f8] hover:bg-white text-[#08090c] text-[12px] font-medium shrink-0 transition-colors"
              >
                {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                {copied ? "Copied" : "Copy"}
              </button>
            </div>
            <p className="mt-3 text-[12.5px] text-[#838a98]">{config.pillNote}</p>
          </div>

          {/* Steps */}
          <div className="border border-white/[0.08] bg-[#0e1015]/70 divide-y divide-white/[0.07] mb-6 text-[13.5px]">
            <div className="flex items-start gap-3.5 p-4">
              <span className="font-mono text-[11px] text-[#22d3ee] pt-0.5">01</span>
              <span>{config.shellHint}</span>
            </div>
            <div className="flex items-start gap-3.5 p-4">
              <span className="font-mono text-[11px] text-[#22d3ee] pt-0.5">02</span>
              <span>Paste the command above and press Enter. Re-running updates an existing install cleanly.</span>
            </div>
            <div className="flex items-start gap-3.5 p-4">
              <span className="font-mono text-[11px] text-[#22d3ee] pt-0.5">03</span>
              <span>
                Launch <strong className="text-[#f3f5f8]">LocalFlow</strong> from your Start Menu / app launcher (or run <code className="font-mono text-[12px] text-[#f3f5f8]">localflow</code>). Hold <kbd className="lf-kbd">Alt</kbd>+<kbd className="lf-kbd">L</kbd> or tap <kbd className="lf-kbd">Alt</kbd>+<kbd className="lf-kbd">.</kbd> to dictate, or highlight text and press <kbd className="lf-kbd">Alt</kbd>+<kbd className="lf-kbd">R</kbd> to read aloud.
              </span>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 text-[12.5px] text-[#838a98]">
            <a
              href={`/api/download?platform=${platform}`}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 hover:text-[#f3f5f8] transition-colors font-mono"
            >
              Inspect install script
              <ArrowUpRight className="h-3.5 w-3.5" />
            </a>
            <Link
              href="/"
              className="inline-flex items-center gap-1.5 hover:text-[#f3f5f8] transition-colors"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to home
            </Link>
          </div>
        </div>
      </main>
    </div>
  );
}
