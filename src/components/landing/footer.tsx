"use client";

import Link from "next/link";
import { LocalFlowMark } from "./brand-mark";

export default function Footer() {
  return (
    <footer className="border-t border-white/[0.08] bg-[#08090c]/85 backdrop-blur-md py-12">
      <div className="mx-auto max-w-[1160px] px-5 sm:px-8">
        <div className="grid gap-8 md:grid-cols-5 pb-10 border-b border-white/[0.07]">
          <div className="md:col-span-2">
            <Link href="/" className="inline-flex items-center gap-2.5 text-[#f3f5f8] mb-3">
              <LocalFlowMark className="h-5 w-5" />
              <span className="text-[15px] font-semibold tracking-[-0.02em]">LocalFlow</span>
            </Link>
            <p className="text-[13.5px] leading-[1.6] text-[#838a98] max-w-sm">
              Free open-source desktop dictation, highlight-to-speech, and a native Rust WebGPU pill. Built by{" "}
              <a
                href="https://agentmemorylabs.com"
                target="_blank"
                rel="noopener noreferrer"
                className="text-[#f3f5f8] hover:text-[#22d3ee] transition-colors"
              >
                Agent Memory Labs
              </a>
              .
            </p>
          </div>

          <div>
            <h4 className="font-mono text-[11px] uppercase tracking-[0.12em] text-[#838a98] mb-3">
              Product
            </h4>
            <ul className="space-y-2 text-[13.5px] text-[#b8bec9]">
              <li><Link href="/download" className="hover:text-white transition-colors">Download</Link></li>
              <li><Link href="/setup" className="hover:text-white transition-colors">Setup Guide</Link></li>
              <li><Link href="/changelog" className="hover:text-white transition-colors">Changelog</Link></li>
              <li><Link href="/dashboard" className="hover:text-white transition-colors">Web Dictation</Link></li>
            </ul>
          </div>

          <div>
            <h4 className="font-mono text-[11px] uppercase tracking-[0.12em] text-[#838a98] mb-3">
              Account
            </h4>
            <ul className="space-y-2 text-[13.5px] text-[#b8bec9]">
              <li><Link href="/signup" className="hover:text-white transition-colors">Create Account</Link></li>
              <li><Link href="/login" className="hover:text-white transition-colors">Log in</Link></li>
            </ul>
          </div>

          <div>
            <h4 className="font-mono text-[11px] uppercase tracking-[0.12em] text-[#838a98] mb-3">
              Source
            </h4>
            <ul className="space-y-2 text-[13.5px] text-[#b8bec9]">
              <li>
                <a
                  href="https://github.com/jarmen423/localflow"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="hover:text-white transition-colors"
                >
                  GitHub Repo
                </a>
              </li>
              <li>
                <a
                  href="https://github.com/jarmen423/localflow/releases"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="hover:text-white transition-colors"
                >
                  Pill Releases
                </a>
              </li>
              <li>
                <a
                  href="https://agentmemorylabs.com"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="hover:text-white transition-colors"
                >
                  Agent Memory Labs
                </a>
              </li>
            </ul>
          </div>
        </div>

        <div className="pt-6 flex flex-col sm:flex-row items-center justify-between gap-3 font-mono text-[11.5px] text-[#565d6b]">
          <span>&copy; {new Date().getFullYear()} LocalFlow · MIT License</span>
          <span>Zero telemetry · No audio retention · 100% free</span>
        </div>
      </div>
    </footer>
  );
}
