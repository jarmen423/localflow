import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";
import { Toaster } from "sonner";

const geist = Geist({
  subsets: ["latin"],
  variable: "--font-geist",
  display: "swap",
});

const geistMono = Geist_Mono({
  subsets: ["latin"],
  variable: "--font-geist-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "LocalFlow — System-Wide AI Dictation, Read Aloud & Native GPU Pill",
  description:
    "Speak naturally, paste formatted text in any app, or highlight anything to hear it read aloud. Powered by a ~15 MB native Rust WebGPU Liquid Glass pill, global hotkeys, and zero-bloat local tools.",
  keywords: [
    "dictation",
    "speech-to-text",
    "text-to-speech",
    "read aloud",
    "voice typing",
    "AI dictation",
    "free dictation tool",
    "WebGPU",
    "Whisper",
  ],
  openGraph: {
    title: "LocalFlow — Speak naturally. Hear anything aloud.",
    description:
      "System-wide AI dictation, highlight-to-speech, and a ~15 MB native Rust GPU pill. One install command, global hotkeys, 100% free.",
    type: "website",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark" suppressHydrationWarning>
      <body className={`${geist.variable} ${geistMono.variable} font-sans antialiased`}>
        {children}
        <Toaster
          position="bottom-right"
          toastOptions={{
            style: {
              background: "hsl(var(--card))",
              color: "hsl(var(--card-foreground))",
              border: "1px solid hsl(var(--border))",
            },
          }}
        />
      </body>
    </html>
  );
}
