"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import {
  Download,
  Key,
  Terminal,
  CheckCircle2,
  ArrowRight,
  Copy,
  Check,
  ExternalLink,
  ArrowLeft,
} from "lucide-react";
import { Input } from "@/components/ui/input";
import { LocalFlowMark } from "@/components/landing/brand-mark";

function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <button
      type="button"
      onClick={handleCopy}
      className="inline-flex items-center gap-1.5 font-mono text-[11.5px] text-[#22d3ee] hover:text-white transition-colors"
    >
      {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
      {copied ? "Copied" : label}
    </button>
  );
}

function ConfigGenerator() {
  const [apiKey, setApiKey] = useState("");
  const [copied, setCopied] = useState(false);

  const config = JSON.stringify({ api_key: apiKey.trim() }, null, 2);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(config);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <label className="text-[13.5px] font-medium text-[#f3f5f8]">Your Groq API Key</label>
        <Input
          type="password"
          placeholder="gsk_..."
          value={apiKey}
          onChange={(e) => setApiKey(e.target.value)}
          className="font-mono text-sm bg-[#08090c] border-white/[0.12]"
        />
        <p className="text-[12.5px] text-[#838a98]">
          Paste your key to generate <code className="font-mono text-[#f3f5f8]">config.json</code> locally in your browser (never uploaded).{" "}
          <a
            href="https://console.groq.com/keys"
            target="_blank"
            rel="noopener noreferrer"
            className="text-[#22d3ee] hover:underline inline-flex items-center gap-0.5"
          >
            Get a free Groq key
            <ExternalLink className="h-3 w-3" />
          </a>
        </p>
      </div>

      {apiKey.trim() && (
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="font-mono text-[11.5px] uppercase tracking-[0.1em] text-[#838a98]">
              config.json
            </span>
            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex items-center gap-1.5 font-mono text-[11.5px] text-[#22d3ee] hover:text-white transition-colors"
            >
              {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? "Copied" : "Copy"}
            </button>
          </div>
          <div className="bg-[#08090c] border border-white/[0.09] rounded-md p-4 font-mono text-[13px] overflow-x-auto">
            <pre className="text-[#f3f5f8]">{config}</pre>
          </div>
          <p className="text-[12px] text-[#838a98]">
            Save to <code className="font-mono text-[#f3f5f8]">~/.localflow/config.json</code> (macOS/Linux) or{" "}
            <code className="font-mono text-[#f3f5f8]">%USERPROFILE%\.localflow\config.json</code> (Windows).
          </p>
        </div>
      )}
    </div>
  );
}

const HOTKEY_REF = [
  { key: "Alt + L", desc: "Raw dictation — hold to speak, release to paste" },
  { key: "Alt + .", desc: "Toggle dictation — tap to start/stop (mouse-button friendly)" },
  { key: "Alt + M", desc: "Format mode — structured outlines, bullets & lists" },
  { key: "Alt + T", desc: "Toggle translation mode (speak any language → English)" },
  { key: "Alt + R", desc: "Read highlighted text aloud (with hover timeline scrubber)" },
  { key: "Alt + Space", desc: "Pause / resume speech · Alt+[ / Alt+] seek 1s" },
  { key: "Alt + J", desc: "Reformat highlighted text (Markdown, JSON, JSONL, CSV)" },
  { key: "Alt + N", desc: "Clean up punctuation & grammar on highlighted text" },
  { key: "Alt + A", desc: "Voice agent — ask a question, paste grounded answer" },
];

export default function SetupPage() {
  const [platform, setPlatform] = useState<"windows" | "macos" | "linux">("windows");

  useEffect(() => {
    const p = navigator.userAgent.toLowerCase();
    if (p.includes("win")) setPlatform("windows");
    else if (p.includes("mac")) setPlatform("macos");
    else setPlatform("linux");
  }, []);

  const installCommand =
    platform === "windows"
      ? "irm https://dictate.agentmemorylabs.com/api/download?platform=windows | iex"
      : platform === "macos"
      ? "curl -fsSL https://dictate.agentmemorylabs.com/api/download?platform=macos | bash"
      : "curl -fsSL https://dictate.agentmemorylabs.com/api/download?platform=linux | bash";

  return (
    <div className="min-h-screen bg-[#08090c] text-[#b8bec9]">
      <header className="border-b border-white/[0.08] bg-[#08090c]/85 backdrop-blur-xl">
        <div className="mx-auto max-w-[880px] h-14 px-5 sm:px-8 flex items-center justify-between">
          <Link href="/" className="flex items-center gap-2.5 text-[#f3f5f8]">
            <LocalFlowMark className="h-5 w-5" />
            <span className="text-[15px] font-semibold tracking-[-0.02em]">LocalFlow</span>
          </Link>
          <div className="flex items-center gap-4 text-[13px]">
            <Link href="/download" className="text-[#838a98] hover:text-[#f3f5f8] transition-colors">
              Download
            </Link>
            <Link href="/" className="inline-flex items-center gap-1.5 text-[#838a98] hover:text-[#f3f5f8] transition-colors">
              <ArrowLeft className="h-3.5 w-3.5" />
              Home
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[880px] px-5 sm:px-8 py-14 sm:py-20 space-y-12">
        <div>
          <div className="lf-slate mb-4">
            <span className="text-[#34d399]">v1.1.0 Setup</span>
            <span>BYOK Cloud · LAN · Local</span>
          </div>
          <h1 className="text-[clamp(30px,4.2vw,46px)] font-semibold tracking-[-0.032em] leading-[1.08] text-[#f3f5f8]">
            Get started with LocalFlow
          </h1>
          <p className="mt-3 text-[16px] text-[#838a98] max-w-2xl">
            Three steps to system-wide dictation, highlight-to-speech, and the native Rust GPU pill. No local web servers required.
          </p>
        </div>

        {/* Step 01 */}
        <section className="lf-panel p-6 sm:p-7 space-y-4">
          <div className="flex items-center gap-3">
            <span className="font-mono text-[11px] text-[#22d3ee]">01</span>
            <Download className="h-4 w-4 text-[#22d3ee]" />
            <h2 className="text-[18px] font-medium text-[#f3f5f8]">Install the Desktop App &amp; GPU Pill</h2>
          </div>
          <p className="text-[14px] text-[#838a98]">
            Installs <code className="font-mono text-[#f3f5f8]">localflow</code>, <code className="font-mono text-[#f3f5f8]">localflow-agent</code>, <code className="font-mono text-[#f3f5f8]">localflow-recover</code>, the prebuilt <code className="font-mono text-[#f3f5f8]">localflow-pill</code> binary, and native Start Menu / desktop shortcuts.
          </p>
          <div className="flex gap-1 p-1 w-fit rounded-md bg-[#08090c] border border-white/[0.08]">
            {(["windows", "macos", "linux"] as const).map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setPlatform(p)}
                className={`px-3 py-1 rounded font-mono text-[12px] transition-colors ${
                  platform === p ? "bg-white/[0.12] text-[#f3f5f8]" : "text-[#838a98] hover:text-white"
                }`}
              >
                {p === "macos" ? "macOS" : p[0].toUpperCase() + p.slice(1)}
              </button>
            ))}
          </div>
          <div className="relative bg-[#08090c] border border-white/[0.09] rounded-md p-4 pr-20 font-mono text-[13px] overflow-x-auto">
            <code className="text-[#f3f5f8]">{installCommand}</code>
            <div className="absolute top-3.5 right-3.5">
              <CopyButton text={installCommand} label="Copy" />
            </div>
          </div>
        </section>

        {/* Step 02 */}
        <section className="lf-panel p-6 sm:p-7 space-y-4">
          <div className="flex items-center gap-3">
            <span className="font-mono text-[11px] text-[#22d3ee]">02</span>
            <Key className="h-4 w-4 text-[#22d3ee]" />
            <h2 className="text-[18px] font-medium text-[#f3f5f8]">Add Your Groq API Key (BYOK)</h2>
          </div>
          <p className="text-[14px] text-[#838a98]">
            LocalFlow uses Groq Whisper for ~50× real-time cloud transcription. Keys are never stored on our servers — they travel only with your transcription request.
          </p>
          <ul className="space-y-2 text-[13.5px] text-[#b8bec9]">
            <li className="flex items-start gap-2.5">
              <CheckCircle2 className="h-4 w-4 text-[#34d399] mt-0.5 shrink-0" />
              <span>
                Create a free key at{" "}
                <a
                  href="https://console.groq.com/keys"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-[#22d3ee] hover:underline inline-flex items-center gap-1"
                >
                  console.groq.com/keys
                  <ExternalLink className="h-3 w-3" />
                </a>
              </span>
            </li>
            <li className="flex items-start gap-2.5">
              <CheckCircle2 className="h-4 w-4 text-[#34d399] mt-0.5 shrink-0" />
              <span>
                Run <code className="font-mono text-[#f3f5f8]">localflow-agent --setup</code> or paste your key into the config generator below.
              </span>
            </li>
          </ul>
          <div className="pt-3 border-t border-white/[0.08]">
            <ConfigGenerator />
          </div>
        </section>

        {/* Step 03 */}
        <section className="lf-panel p-6 sm:p-7 space-y-4">
          <div className="flex items-center gap-3">
            <span className="font-mono text-[11px] text-[#22d3ee]">03</span>
            <Terminal className="h-4 w-4 text-[#22d3ee]" />
            <h2 className="text-[18px] font-medium text-[#f3f5f8]">Launch &amp; Customize</h2>
          </div>
          <p className="text-[14px] text-[#838a98]">
            Open <strong className="text-[#f3f5f8]">LocalFlow</strong> from your Windows Start Menu or Linux app launcher (no terminal window). Wait for the compact vortex → emerald ready chime, then use any hotkey globally.
          </p>
          <div className="grid sm:grid-cols-2 gap-3 font-mono text-[12px]">
            {[
              { cmd: "localflow", desc: "Start GUI app + system tray" },
              { cmd: "localflow-recover", desc: "Recovery Console (Explorer + copy path)" },
              { cmd: "localflow-agent --color-picker", desc: "Customize all 4 pill ribbon chords" },
              { cmd: "localflow-agent --diag", desc: "Verify audio device, deps & pill binary" },
            ].map((item) => (
              <div
                key={item.cmd}
                className="p-3.5 rounded-md bg-[#08090c] border border-white/[0.08] flex flex-col gap-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <code className="text-[#f3f5f8]">{item.cmd}</code>
                  <CopyButton text={item.cmd} label="Copy" />
                </div>
                <span className="text-[11.5px] text-[#838a98] font-sans">{item.desc}</span>
              </div>
            ))}
          </div>
        </section>

        {/* Hotkey Reference */}
        <section className="lf-panel p-6 sm:p-7 space-y-4">
          <h2 className="text-[18px] font-medium text-[#f3f5f8]">Hotkey Reference</h2>
          <div className="grid gap-2.5 sm:grid-cols-2">
            {HOTKEY_REF.map((item) => (
              <div
                key={item.key}
                className="flex items-center gap-3 p-3 rounded-md bg-[#08090c] border border-white/[0.07]"
              >
                <kbd className="lf-kbd shrink-0">{item.key}</kbd>
                <span className="text-[13px] text-[#838a98]">{item.desc}</span>
              </div>
            ))}
          </div>
        </section>

        <div className="pt-4 flex items-center justify-between border-t border-white/[0.08]">
          <Link href="/" className="text-[13.5px] text-[#838a98] hover:text-[#f3f5f8] transition-colors">
            ← Back to homepage
          </Link>
          <Link
            href="/download"
            className="inline-flex items-center gap-2 h-10 px-5 rounded-md bg-[#f3f5f8] hover:bg-white text-[#08090c] text-[13.5px] font-medium transition-colors"
          >
            Go to Download
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </main>
    </div>
  );
}
