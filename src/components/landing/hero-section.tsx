"use client";

import Link from "next/link";
import { ArrowRight, Download } from "lucide-react";
import { HERO_PILL_ORDER, PILL_MODES } from "@/lib/pill-chords";
import { useWebGPUStage } from "./webgpu-stage";

const SPECS = [
  { value: "~15 MB", label: "Native Rust wgpu pill" },
  { value: "50×", label: "Real-time Whisper STT" },
  { value: "0 MB", label: "Idle UI (localhost HTML)" },
  { value: "$0 / MIT", label: "Free, BYOK or local" },
];

export default function HeroSection() {
  const {
    backend,
    mode,
    setMode,
    slotRef,
    onSlotPointerMove,
    onSlotPointerLeave,
    onSlotPointerDown,
    onSlotPointerUp,
    scrollToHash,
  } = useWebGPUStage();

  const activeSpec = PILL_MODES[mode];
  const backendLabel =
    backend === "webgpu"
      ? "WEBGPU · RGBA16F"
      : backend === "webgl2"
      ? "WEBGL2"
      : "WGSL";

  return (
    <section id="hero" className="relative pt-24 pb-16 sm:pt-32 sm:pb-24">
      <div className="mx-auto max-w-[1160px] px-5 sm:px-8">
        <div className="max-w-3xl mx-auto text-center">
          {/* Uppercase mono slate line (overcrank / ytr lineage) */}
          <div data-hero-enter className="mb-6 flex justify-center">
            <Link
              href="/changelog"
              className="lf-slate hover:text-[#f3f5f8] transition-colors"
            >
              <span className="text-[#34d399]">v1.1.0</span>
              <span>Windows · macOS · Linux</span>
              <span>Native GPU Pill + Read Aloud</span>
              <span className="text-[#22d3ee]">{backendLabel}</span>
            </Link>
          </div>

          <h1
            data-hero-enter
            className="text-[clamp(38px,5.8vw,72px)] font-semibold tracking-[-0.038em] leading-[1.02] text-[#f3f5f8] [text-wrap:balance]"
          >
            Speak naturally.
            <br />
            <span className="text-[#838a98]">Hear anything aloud.</span>
          </h1>

          <p
            data-hero-enter
            className="mt-6 text-[16.5px] sm:text-[18px] leading-[1.6] text-[#b8bec9] max-w-[580px] mx-auto [text-wrap:pretty]"
          >
            System-wide AI dictation, highlight-to-speech, and a ~15&nbsp;MB native
            Rust Liquid Glass pill. Global hotkeys in every app — one command to
            install, zero subscription.
          </p>

          <div
            data-hero-enter
            className="mt-8 flex flex-wrap items-center justify-center gap-3"
          >
            <a
              href="#install"
              onClick={(e) => {
                e.preventDefault();
                scrollToHash("install");
              }}
              className="inline-flex items-center gap-2 h-11 px-6 rounded-md bg-[#f3f5f8] hover:bg-white text-[#08090c] text-[14.5px] font-medium transition-colors"
            >
              <Download className="h-4 w-4" />
              Install Desktop App
            </a>
            <Link
              href="/setup"
              className="inline-flex items-center gap-2 h-11 px-5 rounded-md border border-white/[0.14] hover:border-white/[0.28] bg-[#0e1015]/60 text-[#f3f5f8] text-[14.5px] font-medium backdrop-blur-sm transition-colors"
            >
              Setup Guide
              <ArrowRight className="h-4 w-4 text-[#838a98]" />
            </Link>
          </div>
        </div>

        {/* Live Interactive WebGPU Liquid Glass Pill Stage Slot */}
        <div data-hero-enter className="mt-12 sm:mt-16 max-w-2xl mx-auto">
          {/* Transparent hit-target locked pixel-for-pixel to the WebGPU SDF pill */}
          <div
            ref={slotRef}
            id="lf-pill-slot"
            onPointerMove={onSlotPointerMove}
            onPointerLeave={onSlotPointerLeave}
            onPointerDown={onSlotPointerDown}
            onPointerUp={onSlotPointerUp}
            className={`relative h-[132px] sm:h-[148px] w-full flex items-center justify-center select-none ${
              mode === "speaking" ? "cursor-pointer" : "cursor-default"
            }`}
            role="img"
            aria-label={`Live WebGPU Liquid Glass pill preview in ${activeSpec.label} state`}
          >
            <span className="sr-only">{activeSpec.caption}</span>
          </div>

          {/* Minimal state switcher directly below the live GPU pill */}
          <div className="flex flex-col items-center gap-3">
            <div
              className="inline-flex flex-wrap items-center justify-center gap-1 p-1 rounded-lg border border-white/[0.08] bg-[#0e1015]/75 backdrop-blur-md"
              role="tablist"
              aria-label="Preview pill shader states"
            >
              {HERO_PILL_ORDER.map((id) => {
                const spec = PILL_MODES[id];
                const active = mode === id;
                return (
                  <button
                    key={id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setMode(id)}
                    className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-md font-mono text-[11.5px] transition-colors ${
                      active
                        ? "bg-white/[0.10] text-[#f3f5f8]"
                        : "text-[#838a98] hover:text-[#d5dbe6]"
                    }`}
                  >
                    <span
                      className="h-1.5 w-1.5 rounded-full"
                      style={{
                        backgroundColor: spec.accentHex,
                        opacity: active ? 1 : 0.45,
                      }}
                    />
                    {spec.label}
                  </button>
                );
              })}
            </div>

            <div className="flex flex-col items-center gap-0.5 text-center font-mono text-[11.5px] text-[#838a98]">
              <span className="text-[#f3f5f8]/90">{activeSpec.hotkey}</span>
              <span>{activeSpec.caption}</span>
            </div>
          </div>
        </div>

        {/* Architectural 4-column engineering spec bar */}
        <div
          data-reveal
          className="mt-16 sm:mt-20 grid grid-cols-2 md:grid-cols-4 border-y border-white/[0.08] bg-[#08090c]/55 backdrop-blur-sm"
        >
          {SPECS.map((spec, idx) => (
            <div
              key={spec.label}
              className={`py-6 px-4 sm:px-6 text-center md:text-left ${
                idx > 0 ? "md:border-l md:border-white/[0.08]" : ""
              } ${idx >= 2 ? "border-t border-white/[0.08] md:border-t-0" : ""} ${
                idx % 2 === 1 ? "border-l border-white/[0.08] md:border-l" : ""
              }`}
            >
              <div className="font-mono text-[22px] sm:text-[26px] font-medium tracking-[-0.03em] text-[#f3f5f8] tabular-nums">
                {spec.value}
              </div>
              <div className="mt-1 text-[12.5px] text-[#838a98]">{spec.label}</div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
