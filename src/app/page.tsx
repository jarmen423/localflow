"use client";

import { useState, useEffect } from "react";
import { WebGPUStageProvider } from "@/components/landing/webgpu-stage";
import Navbar from "@/components/landing/navbar";
import HeroSection from "@/components/landing/hero-section";
import FeatureShowcase from "@/components/landing/feature-showcase";
import CTASections from "@/components/landing/cta-sections";
import Footer from "@/components/landing/footer";

export default function LandingPage() {
  const [user, setUser] = useState<{ name: string | null; email: string } | null>(null);

  useEffect(() => {
    fetch("/api/auth/me", { credentials: "include" })
      .then((r) => r.json())
      .then((data) => {
        if (data.success) setUser(data.user);
      })
      .catch(() => {});
  }, []);

  return (
    <WebGPUStageProvider>
      <main id="main" className="min-h-screen text-[#b8bec9]">
        <Navbar user={user} setUser={setUser} />
        <HeroSection />
        <FeatureShowcase />
        <CTASections user={user} />
        <Footer />
      </main>
    </WebGPUStageProvider>
  );
}
