"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { ArrowUpRight, Menu, X } from "lucide-react";
import { LocalFlowMark } from "./brand-mark";
import { useWebGPUStage } from "./webgpu-stage";

export default function Navbar({
  user,
  setUser,
}: {
  user: { name: string | null; email: string } | null;
  setUser: (u: { name: string | null; email: string } | null) => void;
}) {
  const [scrolled, setScrolled] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const { scrollToHash } = useWebGPUStage();

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 18);
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const navAnchor = (e: React.MouseEvent<HTMLAnchorElement>, id: string) => {
    e.preventDefault();
    setMobileOpen(false);
    scrollToHash(id);
  };

  return (
    <header
      className={`fixed top-0 left-0 right-0 z-50 h-14 transition-colors duration-200 border-b ${
        scrolled
          ? "bg-[#08090c]/82 backdrop-blur-xl border-white/[0.08]"
          : "bg-[#08090c]/30 backdrop-blur-sm border-white/[0.04]"
      }`}
    >
      <div className="mx-auto flex h-full max-w-[1160px] items-center justify-between px-5 sm:px-8">
        <Link href="/" className="flex items-center gap-2.5 text-[#f3f5f8]">
          <LocalFlowMark className="h-6 w-6" />
          <span className="text-[15px] font-semibold tracking-[-0.02em]">LocalFlow</span>
          <span className="hidden sm:inline-block font-mono text-[10px] tracking-[0.12em] uppercase text-[#838a98] border border-white/[0.09] px-1.5 py-0.5 rounded">
            v1.1
          </span>
        </Link>

        <nav className="hidden md:flex items-center gap-7 text-[13.5px] text-[#b8bec9]" aria-label="Primary">
          <a
            href="#capabilities"
            onClick={(e) => navAnchor(e, "capabilities")}
            className="hover:text-[#f3f5f8] transition-colors"
          >
            Capabilities
          </a>
          <a
            href="#hotkeys"
            onClick={(e) => navAnchor(e, "hotkeys")}
            className="hover:text-[#f3f5f8] transition-colors"
          >
            Hotkeys
          </a>
          <a
            href="#install"
            onClick={(e) => navAnchor(e, "install")}
            className="hover:text-[#f3f5f8] transition-colors"
          >
            Install
          </a>
          <Link href="/setup" className="hover:text-[#f3f5f8] transition-colors">
            Setup
          </Link>
          <Link href="/changelog" className="hover:text-[#f3f5f8] transition-colors">
            Changelog
          </Link>
          <a
            href="https://github.com/jarmen423/localflow"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 hover:text-[#f3f5f8] transition-colors"
          >
            GitHub
            <ArrowUpRight className="h-3.5 w-3.5 text-[#838a98]" />
          </a>
        </nav>

        <div className="hidden md:flex items-center gap-3">
          {user ? (
            <>
              <Link
                href="/dashboard"
                className="text-[13px] text-[#b8bec9] hover:text-[#f3f5f8] px-2.5 py-1.5 transition-colors"
              >
                Dashboard
              </Link>
              <button
                type="button"
                onClick={async () => {
                  await fetch("/api/auth/logout", { method: "POST" });
                  setUser(null);
                }}
                className="h-8 px-3.5 text-[13px] font-medium text-[#f3f5f8] border border-white/[0.14] hover:border-white/[0.3] bg-white/[0.04] rounded-md transition-colors"
              >
                Log out
              </button>
            </>
          ) : (
            <>
              <Link
                href="/login"
                className="text-[13px] text-[#b8bec9] hover:text-[#f3f5f8] px-2.5 py-1.5 transition-colors"
              >
                Log in
              </Link>
              <a
                href="#install"
                onClick={(e) => navAnchor(e, "install")}
                className="inline-flex items-center h-8 px-3.5 text-[13px] font-medium text-[#08090c] bg-[#f3f5f8] hover:bg-white rounded-md transition-colors"
              >
                Install Free
              </a>
            </>
          )}
        </div>

        <button
          type="button"
          className="md:hidden p-1.5 text-[#b8bec9] hover:text-[#f3f5f8]"
          aria-label="Toggle navigation"
          onClick={() => setMobileOpen((v) => !v)}
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      {mobileOpen && (
        <div className="md:hidden border-b border-white/[0.08] bg-[#08090c]/95 backdrop-blur-xl px-5 py-4 space-y-3 text-sm text-[#b8bec9]">
          <a href="#capabilities" onClick={(e) => navAnchor(e, "capabilities")} className="block py-1 hover:text-white">
            Capabilities
          </a>
          <a href="#hotkeys" onClick={(e) => navAnchor(e, "hotkeys")} className="block py-1 hover:text-white">
            Hotkeys
          </a>
          <a href="#install" onClick={(e) => navAnchor(e, "install")} className="block py-1 hover:text-white">
            Install
          </a>
          <Link href="/setup" onClick={() => setMobileOpen(false)} className="block py-1 hover:text-white">
            Setup
          </Link>
          <Link href="/changelog" onClick={() => setMobileOpen(false)} className="block py-1 hover:text-white">
            Changelog
          </Link>
          <div className="pt-2 border-t border-white/[0.08] flex gap-2.5">
            {user ? (
              <Link
                href="/dashboard"
                className="flex-1 text-center py-2 rounded-md border border-white/[0.14] text-white"
              >
                Dashboard
              </Link>
            ) : (
              <>
                <Link
                  href="/login"
                  className="flex-1 text-center py-2 rounded-md border border-white/[0.14] text-[#b8bec9]"
                >
                  Log in
                </Link>
                <a
                  href="#install"
                  onClick={(e) => navAnchor(e, "install")}
                  className="flex-1 text-center py-2 rounded-md bg-[#f3f5f8] text-[#08090c] font-medium"
                >
                  Install Free
                </a>
              </>
            )}
          </div>
        </div>
      )}
    </header>
  );
}
