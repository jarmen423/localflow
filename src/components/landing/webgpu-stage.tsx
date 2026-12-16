"use client";

import React, { createContext, useContext, useEffect, useRef, useState } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";
import {
  PILL_MODES,
  type PillModeId,
  type StageFrameState,
  type StageRenderer,
} from "@/lib/pill-chords";
import { createWebGPUStage } from "@/lib/webgpu-stage";
import { createWebGL2Stage } from "@/lib/webgl2-fallback";

const BTN_PAUSE_X = -80;
const RAIL_LEFT_X = -58;
const RAIL_RIGHT_X = 44;
const BTN_BACK1S_X = 64;
const BTN_SKIP_X = 84;

export interface PillInteractiveController {
  backend: "webgpu" | "webgl2" | "loading" | "none";
  mode: PillModeId;
  setMode: (mode: PillModeId) => void;
  isPaused: boolean;
  progress: number;
  slotRef: React.RefObject<HTMLDivElement | null>;
  onSlotPointerMove: (e: React.PointerEvent<HTMLDivElement>) => void;
  onSlotPointerLeave: () => void;
  onSlotPointerDown: (e: React.PointerEvent<HTMLDivElement>) => void;
  onSlotPointerUp: () => void;
  scrollToHash: (id: string) => void;
}

const StageContext = createContext<PillInteractiveController | null>(null);

export function useWebGPUStage() {
  const ctx = useContext(StageContext);
  if (!ctx) throw new Error("useWebGPUStage must be used within WebGPUStageProvider");
  return ctx;
}

function lerp(a: number, b: number, t: number) {
  return a + (b - a) * t;
}

function lerpRgb(
  out: [number, number, number],
  target: [number, number, number],
  k: number
) {
  out[0] += (target[0] - out[0]) * k;
  out[1] += (target[1] - out[1]) * k;
  out[2] += (target[2] - out[2]) * k;
}

const CHAPTER_CHORDS: PillModeId[] = [
  "dictating",   // Hero
  "refining",    // 01 Capabilities
  "speaking",    // 02 Hotkeys
  "translating", // 03 Workflow
  "ready",       // 04 Install
];

export function WebGPUStageProvider({ children }: { children: React.ReactNode }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const slotRef = useRef<HTMLDivElement | null>(null);
  const lenisRef = useRef<Lenis | null>(null);

  const [backend, setBackend] = useState<"webgpu" | "webgl2" | "loading" | "none">("loading");
  const [mode, setModeState] = useState<PillModeId>("dictating");
  const [isPaused, setIsPaused] = useState(false);
  const [uiProgress, setUiProgress] = useState(0.36);

  // Mutable live simulation state updated at 60fps without React re-renders
  const simRef = useRef({
    mode: "dictating" as PillModeId,
    chapterMode: "dictating" as PillModeId,
    inHero: true,
    bootClock: 0,
    bootPhase: "booting" as "booting" | "ready",
    widthPt: 120,
    heightPt: 28,
    hoverTarget: 0,
    hoverT: 0,
    hoverZone: 0,
    scrubPreview: -1,
    draggingRail: false,
    isPaused: false,
    progress: 0.36,
    pillScale: 1.55,
    cursorX: -9999,
    cursorY: -9999,
    cursorStrength: 0,
    cursorTarget: 0,
    scrollProgress: 0,
    ambientAlpha: 0.96,
    c0: [...PILL_MODES.dictating.chord[0]] as [number, number, number],
    c1: [...PILL_MODES.dictating.chord[1]] as [number, number, number],
    c2: [...PILL_MODES.dictating.chord[2]] as [number, number, number],
    c3: [...PILL_MODES.dictating.chord[3]] as [number, number, number],
  });

  const setMode = (next: PillModeId) => {
    setModeState(next);
    const sim = simRef.current;
    sim.mode = next;
    sim.hoverZone = 0;
    sim.scrubPreview = -1;
    sim.draggingRail = false;
    if (next === "booting") {
      sim.bootClock = 0;
      sim.bootPhase = "booting";
    }
    if (next !== "speaking") {
      sim.hoverTarget = 0;
    }
  };

  // Convert pointer inside #lf-pill-slot to pill logical point space (matches acoustic.wgsl)
  const pointerToPillPt = (e: React.PointerEvent<HTMLDivElement>) => {
    const el = slotRef.current;
    if (!el) return { x: 999, y: 999 };
    const r = el.getBoundingClientRect();
    const cx = r.left + r.width * 0.5;
    const cy = r.top + r.height * 0.5;
    const scale = simRef.current.pillScale;
    return {
      x: (e.clientX - cx) / scale,
      y: (e.clientY - cy) / scale,
    };
  };

  const computeZone = (ptX: number, ptY: number) => {
    if (Math.abs(ptY) > 18) return { zone: 0, preview: -1 };
    if (Math.abs(ptX - BTN_PAUSE_X) <= 13) return { zone: 1, preview: -1 };
    if (ptX >= RAIL_LEFT_X - 6 && ptX <= RAIL_RIGHT_X + 6) {
      const p = Math.min(1, Math.max(0, (ptX - RAIL_LEFT_X) / (RAIL_RIGHT_X - RAIL_LEFT_X)));
      return { zone: 2, preview: p };
    }
    if (Math.abs(ptX - BTN_BACK1S_X) <= 11) return { zone: 3, preview: -1 };
    if (Math.abs(ptX - BTN_SKIP_X) <= 11) return { zone: 4, preview: -1 };
    return { zone: 0, preview: -1 };
  };

  const onSlotPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const sim = simRef.current;
    if (sim.mode !== "speaking") {
      sim.hoverTarget = 0;
      sim.hoverZone = 0;
      sim.scrubPreview = -1;
      return;
    }
    const pt = pointerToPillPt(e);
    const halfW = sim.widthPt * 0.5 + 14;
    const inside = Math.abs(pt.x) <= halfW && Math.abs(pt.y) <= 24;
    sim.hoverTarget = inside ? 1 : 0;
    if (inside) {
      const { zone, preview } = computeZone(pt.x, pt.y);
      sim.hoverZone = zone;
      sim.scrubPreview = preview;
      if (sim.draggingRail && preview >= 0) {
        sim.progress = preview;
        setUiProgress(preview);
      }
    } else if (!sim.draggingRail) {
      sim.hoverZone = 0;
      sim.scrubPreview = -1;
    }
  };

  const onSlotPointerLeave = () => {
    const sim = simRef.current;
    sim.hoverTarget = 0;
    sim.hoverZone = 0;
    sim.scrubPreview = -1;
    sim.draggingRail = false;
  };

  const onSlotPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    const sim = simRef.current;
    if (sim.mode !== "speaking") return;
    const pt = pointerToPillPt(e);
    const { zone, preview } = computeZone(pt.x, pt.y);
    if (zone === 1) {
      sim.isPaused = !sim.isPaused;
      setIsPaused(sim.isPaused);
    } else if (zone === 2 && preview >= 0) {
      sim.draggingRail = true;
      sim.progress = preview;
      setUiProgress(preview);
    } else if (zone === 3) {
      sim.progress = Math.max(0, sim.progress - 0.1);
      setUiProgress(sim.progress);
    } else if (zone === 4) {
      sim.progress = 0.04;
      sim.isPaused = false;
      setIsPaused(false);
      setUiProgress(sim.progress);
    }
  };

  const onSlotPointerUp = () => {
    simRef.current.draggingRail = false;
  };

  const scrollToHash = (id: string) => {
    const clean = id.replace(/^#/, "");
    const el = document.getElementById(clean);
    if (!el) return;
    if (lenisRef.current) {
      lenisRef.current.scrollTo(el, { offset: -64, duration: 1.1 });
    } else {
      el.scrollIntoView({ behavior: "smooth" });
    }
  };

  useEffect(() => {
    gsap.registerPlugin(ScrollTrigger);
    ScrollTrigger.config({ ignoreMobileResize: true });

    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    // Smooth Lenis scroll synced to GSAP ticker (matching overcrank.cloud / mut-home-v2)
    let lenis: Lenis | null = null;
    let tickerFn: ((time: number) => void) | null = null;
    if (!reduced) {
      lenis = new Lenis({
        lerp: 0.1,
        smoothWheel: true,
        wheelMultiplier: 0.95,
      });
      lenisRef.current = lenis;
      lenis.on("scroll", ScrollTrigger.update);
      tickerFn = (t: number) => lenis?.raf(t * 1000);
      gsap.ticker.add(tickerFn);
      gsap.ticker.lagSmoothing(0);
    }

    // Track pointer for subtle lattice + ribbon proximity
    const onPointerMove = (e: PointerEvent) => {
      simRef.current.cursorX = e.clientX;
      simRef.current.cursorY = e.clientY;
      simRef.current.cursorTarget = 1;
    };
    const onPointerLeave = () => {
      simRef.current.cursorTarget = 0;
    };
    window.addEventListener("pointermove", onPointerMove, { passive: true });
    window.addEventListener("pointerleave", onPointerLeave, { passive: true });

    // Restrained GSAP ScrollTrigger reveals + chapter-linked shader mood shifts
    const gsapCtx = gsap.context(() => {
      // Overall page scroll progress for subtle ribbon drift
      ScrollTrigger.create({
        start: 0,
        end: "max",
        onUpdate: (self) => {
          simRef.current.scrollProgress = self.progress;
        },
      });

      // Hero visibility vs reading chapters: calm ambient down smoothly below hero
      const heroEl = document.getElementById("hero");
      if (heroEl) {
        ScrollTrigger.create({
          trigger: heroEl,
          start: "top top",
          end: "bottom top",
          scrub: true,
          onUpdate: (self) => {
            simRef.current.inHero = self.progress < 0.72;
            simRef.current.ambientAlpha = lerp(0.96, 0.28, Math.min(1, self.progress * 1.25));
          },
        });
      }

      // Shift ambient ribbon chord gently as user enters each chapter
      const chapterIds = ["hero", "capabilities", "hotkeys", "workflow", "install"];
      chapterIds.forEach((cid, idx) => {
        const el = document.getElementById(cid);
        if (!el) return;
        const targetMode = CHAPTER_CHORDS[idx] ?? "dictating";
        ScrollTrigger.create({
          trigger: el,
          start: "top 58%",
          end: "bottom 42%",
          onEnter: () => {
            simRef.current.chapterMode = targetMode;
          },
          onEnterBack: () => {
            simRef.current.chapterMode = targetMode;
          },
        });
      });

      if (!reduced) {
        // Staggered hero entrance
        gsap.from("[data-hero-enter]", {
          y: 16,
          opacity: 0,
          duration: 0.7,
          stagger: 0.065,
          ease: "power3.out",
          clearProps: "transform",
        });

        // Chapter rule hairlines draw left-to-right cleanly
        gsap.utils.toArray<HTMLElement>("[data-rule]").forEach((rule) => {
          gsap.from(rule, {
            scaleX: 0,
            duration: 0.75,
            ease: "power3.out",
            scrollTrigger: {
              trigger: rule,
              start: "top 90%",
              once: true,
            },
          });
        });

        // Subtle editorial element reveals
        gsap.utils.toArray<HTMLElement>("[data-reveal]").forEach((el) => {
          gsap.from(el, {
            y: 18,
            opacity: 0,
            duration: 0.65,
            ease: "power3.out",
            clearProps: "transform",
            scrollTrigger: {
              trigger: el,
              start: "top 88%",
              once: true,
            },
          });
        });

        // Staggered hairline grids (capabilities, hotkeys, steps)
        gsap.utils.toArray<HTMLElement>("[data-stagger-group]").forEach((group) => {
          const items = group.querySelectorAll("[data-stagger-item]");
          if (!items.length) return;
          gsap.from(items, {
            y: 16,
            opacity: 0,
            duration: 0.55,
            stagger: 0.055,
            ease: "power3.out",
            clearProps: "transform",
            scrollTrigger: {
              trigger: group,
              start: "top 86%",
              once: true,
            },
          });
        });

        // Workflow hairline connector scrub
        const pipeLine = document.getElementById("workflow-progress-line");
        if (pipeLine) {
          gsap.fromTo(
            pipeLine,
            { scaleX: 0 },
            {
              scaleX: 1,
              ease: "none",
              scrollTrigger: {
                trigger: "#workflow",
                start: "top 72%",
                end: "bottom 65%",
                scrub: 0.5,
              },
            }
          );
        }
      }
    });

    // Boot real WebGPU 4-pass HDR stage, falling back cleanly to WebGL2
    const canvas = canvasRef.current;
    let renderer: StageRenderer | null = null;
    let cancelled = false;
    let rafId = 0;

    const handleResize = () => {
      if (!renderer || !canvas) return;
      renderer.resize(window.innerWidth, window.innerHeight, window.devicePixelRatio || 1);
      simRef.current.pillScale = window.innerWidth < 640 ? 1.2 : 1.55;
    };

    const startRenderer = async () => {
      if (!canvas) return;
      const mountFallback = () => {
        if (cancelled) return;
        const glStage = createWebGL2Stage(canvas);
        if (glStage) {
          renderer = glStage;
          setBackend("webgl2");
          handleResize();
        } else {
          setBackend("none");
        }
      };

      try {
        const gpuStage = await createWebGPUStage(canvas, {
          basePath: "/shaders/",
          onLost: () => {
            renderer?.destroy();
            renderer = null;
            mountFallback();
          },
        });
        if (cancelled) {
          gpuStage?.destroy();
          return;
        }
        if (gpuStage) {
          renderer = gpuStage;
          setBackend("webgpu");
          handleResize();
        } else {
          mountFallback();
        }
      } catch (err) {
        console.warn("WebGPU unavailable, using WebGL2 fallback:", err);
        mountFallback();
      }

      if (cancelled || !renderer) return;

      let lastTs = performance.now();
      let elapsed = 0;

      const tick = (now: number) => {
        if (cancelled) return;
        const dt = Math.min(0.05, Math.max(0.001, (now - lastTs) / 1000));
        lastTs = now;

        if (!document.hidden && renderer) {
          if (!reduced) elapsed += dt;
          const sim = simRef.current;

          // Determine active color chord: hero interactive mode when in hero, chapter mood while scrolling
          const chordSource = sim.inHero ? sim.mode : sim.chapterMode;
          let activeSpec = PILL_MODES[sim.mode];
          let motionCode = activeSpec.motionCode;
          let bootProgress = 0;

          // If user selects Boot Vortex, play the authentic Booting -> Ready emerald bloom cycle!
          if (sim.mode === "booting") {
            sim.bootClock = (sim.bootClock + dt) % 3.6;
            if (sim.bootClock < 1.35) {
              sim.bootPhase = "booting";
              motionCode = 10;
              bootProgress = sim.bootClock / 1.35;
              activeSpec = PILL_MODES.booting;
            } else {
              sim.bootPhase = "ready";
              motionCode = 9;
              bootProgress = Math.min(1, (sim.bootClock - 1.35) / 1.9);
              activeSpec = PILL_MODES.ready;
            }
          }

          // Smooth color chord interpolation (4 optical ribbons)
          const targetChord = PILL_MODES[chordSource].chord;
          const colorLerp = 1 - Math.exp(-dt * 6.0);
          lerpRgb(sim.c0, targetChord[0], colorLerp);
          lerpRgb(sim.c1, targetChord[1], colorLerp);
          lerpRgb(sim.c2, targetChord[2], colorLerp);
          lerpRgb(sim.c3, targetChord[3], colorLerp);

          // Spring hover timeline expansion for Read Aloud mode
          const hoverK = 1 - Math.exp(-dt * 12.0);
          sim.hoverT += (sim.hoverTarget - sim.hoverT) * hoverK;

          const targetW =
            sim.mode === "speaking"
              ? lerp(activeSpec.widthPt, 208, sim.hoverT)
              : sim.mode === "booting" && sim.bootPhase === "ready"
              ? lerp(28, 116, Math.min(1, bootProgress * 2.2))
              : activeSpec.widthPt;
          const targetH = sim.mode === "speaking" ? lerp(28, 34, sim.hoverT) : 28;
          const dimK = 1 - Math.exp(-dt * 11.0);
          sim.widthPt += (targetW - sim.widthPt) * dimK;
          sim.heightPt += (targetH - sim.heightPt) * dimK;

          // Advance synthetic TTS progress smoothly when playing
          if (sim.mode === "speaking" && !sim.isPaused && !sim.draggingRail && !reduced) {
            sim.progress = (sim.progress + dt * 0.055) % 1;
          }

          // Smooth cursor presence
          sim.cursorStrength += (sim.cursorTarget - sim.cursorStrength) * (1 - Math.exp(-dt * 7));

          // Locate hero pill DOM slot in viewport coordinates so WebGPU pill locks cleanly to it
          let pillCx = window.innerWidth * 0.5;
          let pillCy = window.innerHeight * 0.62;
          let pillAlpha = 0;
          const slotEl = slotRef.current;
          if (slotEl) {
            const rect = slotEl.getBoundingClientRect();
            pillCx = rect.left + rect.width * 0.5;
            pillCy = rect.top + rect.height * 0.5;
            // Fade pill cleanly as slot approaches top HUD
            const topFade = Math.min(1, Math.max(0, (rect.top - 36) / 110));
            const botFade = Math.min(1, Math.max(0, (window.innerHeight - rect.top) / 100));
            pillAlpha = topFade * botFade;
          }

          const fieldY = sim.inHero
            ? pillCy
            : window.innerHeight * lerp(0.55, 0.42, sim.scrollProgress);

          // Synthetic lively voice level for visual demonstration
          const voiceLevel =
            sim.mode === "speaking" && sim.isPaused
              ? 0.14
              : 0.48 + 0.34 * Math.abs(Math.sin(elapsed * 2.15) * Math.cos(elapsed * 1.22));

          const frame: StageFrameState = {
            time: reduced ? 2.4 : elapsed,
            pillCx,
            pillCy,
            pillScale: sim.pillScale,
            pillAlpha,
            widthPt: sim.widthPt,
            heightPt: sim.heightPt,
            hoverT: sim.hoverT,
            progress: sim.progress,
            motionCode: sim.mode === "speaking" && sim.isPaused ? 3 : motionCode,
            level: voiceLevel,
            isPaused: sim.isPaused,
            hoverZone: sim.hoverZone,
            cursorX: sim.cursorX,
            cursorY: sim.cursorY,
            cursorStrength: sim.cursorStrength,
            scrollProgress: sim.scrollProgress,
            ambientAlpha: sim.ambientAlpha,
            fieldY,
            scrubPreview: sim.scrubPreview,
            bootProgress,
            c0: sim.c0,
            c1: sim.c1,
            c2: sim.c2,
            c3: sim.c3,
            chroma: 1.24,
            glow: 1.16,
            halation: 0.42,
            grain: reduced ? 0.0 : 0.016,
            vignette: 0.28,
          };

          renderer.render(frame);
        }

        if (!reduced) {
          rafId = requestAnimationFrame(tick);
        }
      };

      rafId = requestAnimationFrame(tick);
    };

    window.addEventListener("resize", handleResize);
    startRenderer();

    return () => {
      cancelled = true;
      cancelAnimationFrame(rafId);
      window.removeEventListener("resize", handleResize);
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerleave", onPointerLeave);
      gsapCtx.revert();
      if (tickerFn) gsap.ticker.remove(tickerFn);
      lenis?.destroy();
      lenisRef.current = null;
      renderer?.destroy();
    };
  }, []);

  const value: PillInteractiveController = {
    backend,
    mode,
    setMode,
    isPaused,
    progress: uiProgress,
    slotRef,
    onSlotPointerMove,
    onSlotPointerLeave,
    onSlotPointerDown,
    onSlotPointerUp,
    scrollToHash,
  };

  return (
    <StageContext.Provider value={value}>
      {/* Fixed HDR WebGPU / WebGL2 Stage behind the entire landing page */}
      <div
        className="fixed inset-0 z-0 pointer-events-none bg-[#08090c]"
        aria-hidden="true"
      >
        <canvas
          ref={canvasRef}
          className={`block w-full h-full transition-opacity duration-500 ${
            backend === "webgpu" || backend === "webgl2" ? "opacity-100" : "opacity-0"
          }`}
        />
      </div>
      <div className="relative z-10">{children}</div>
    </StageContext.Provider>
  );
}
