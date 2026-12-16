import type { ReactElement } from "react";
import Link from "next/link";
import { readFileSync } from "fs";
import { join } from "path";
import { ArrowLeft } from "lucide-react";
import { LocalFlowMark } from "@/components/landing/brand-mark";

export const dynamic = "force-dynamic";

function renderMarkdown(md: string): ReactElement[] {
  const lines = md.split("\n");
  const out: ReactElement[] = [];
  let bullets: string[] = [];
  let inCode = false;
  let codeBuf: string[] = [];
  let key = 0;

  const flushBullets = () => {
    if (bullets.length) {
      out.push(
        <ul key={key++} className="list-disc pl-5 space-y-1.5 my-3 text-[14px] text-[#b8bec9]">
          {bullets.map((b, i) => (
            <li key={i} dangerouslySetInnerHTML={{ __html: inline(b) }} />
          ))}
        </ul>
      );
      bullets = [];
    }
  };

  const inline = (s: string) =>
    s
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/\*\*([^*]+)\*\*/g, '<strong class="text-[#f3f5f8] font-medium">$1</strong>')
      .replace(
        /`([^`]+)`/g,
        '<code class="px-1.5 py-0.5 rounded bg-white/[0.06] border border-white/[0.08] text-[12px] font-mono text-[#f3f5f8]">$1</code>'
      );

  for (const raw of lines) {
    const line = raw;
    if (line.startsWith("```")) {
      flushBullets();
      if (!inCode) {
        inCode = true;
        codeBuf = [];
      } else {
        out.push(
          <pre
            key={key++}
            className="rounded-md bg-[#0e1015] border border-white/[0.08] p-3.5 my-3 overflow-x-auto"
          >
            <code className="text-[12px] font-mono text-[#f3f5f8]">{codeBuf.join("\n")}</code>
          </pre>
        );
        inCode = false;
      }
      continue;
    }
    if (inCode) {
      codeBuf.push(line);
      continue;
    }
    if (line.startsWith("## ")) {
      flushBullets();
      out.push(
        <h2
          key={key++}
          className="text-[22px] font-semibold tracking-[-0.02em] text-[#f3f5f8] mt-10 mb-3 pt-6 border-t border-white/[0.08]"
        >
          {line.replace(/^##\s+/, "")}
        </h2>
      );
    } else if (line.startsWith("### ")) {
      flushBullets();
      out.push(
        <h3 key={key++} className="text-[16px] font-medium text-[#f3f5f8] mt-6 mb-2">
          {line.replace(/^###\s+/, "")}
        </h3>
      );
    } else if (line.startsWith("---")) {
      flushBullets();
      out.push(<hr key={key++} className="my-6 border-white/[0.08]" />);
    } else if (line.startsWith("- ") || line.startsWith("* ")) {
      bullets.push(line.replace(/^[-*]\s+/, ""));
    } else if (line.trim() === "") {
      flushBullets();
    } else {
      flushBullets();
      out.push(
        <p
          key={key++}
          className="text-[14px] text-[#838a98] leading-relaxed my-2"
          dangerouslySetInnerHTML={{ __html: inline(line) }}
        />
      );
    }
  }
  flushBullets();
  return out;
}

function readChangelog(): string {
  try {
    const p = join(process.cwd(), "CHANGELOG.md");
    return readFileSync(p, "utf-8");
  } catch {
    return "# Changelog\n\nChangelog is currently unavailable.";
  }
}

function readVersion(): string {
  try {
    const p = join(process.cwd(), "agent", "version.txt");
    return readFileSync(p, "utf-8").trim();
  } catch {
    return "1.1.0";
  }
}

export default function ChangelogPage() {
  const md = readChangelog();
  const version = readVersion();
  return (
    <div className="min-h-screen bg-[#08090c] text-[#b8bec9]">
      <header className="border-b border-white/[0.08] bg-[#08090c]/85 backdrop-blur-xl">
        <div className="mx-auto max-w-[820px] h-14 px-5 sm:px-8 flex items-center justify-between">
          <Link href="/" className="flex items-center gap-2.5 text-[#f3f5f8]">
            <LocalFlowMark className="h-5 w-5" />
            <span className="text-[15px] font-semibold tracking-[-0.02em]">LocalFlow</span>
          </Link>
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 text-[13px] text-[#838a98] hover:text-[#f3f5f8] transition-colors"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to home
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-[820px] px-5 sm:px-8 py-14 sm:py-20">
        <div className="mb-10">
          <div className="lf-slate mb-4">
            <span className="text-[#34d399]">Current: v{version}</span>
            <span>Desktop Agent + Pill + API</span>
          </div>
          <h1 className="text-[clamp(30px,4.2vw,44px)] font-semibold tracking-[-0.032em] leading-[1.08] text-[#f3f5f8]">
            Release Changelog
          </h1>
          <p className="mt-2.5 text-[15.5px] text-[#838a98]">
            Every release of the LocalFlow desktop app, native GPU pill, and hosted API.
          </p>
        </div>

        <article>{renderMarkdown(md)}</article>
      </main>
    </div>
  );
}
