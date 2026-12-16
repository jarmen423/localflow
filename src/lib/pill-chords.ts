/**
 * Curated 4-ribbon optical color chords ported directly from `pill/src/state.rs`.
 * Each chord leads with Pure Pearl White (`#F8FAFC`) + 3 balanced jewel tones.
 */

export type PillModeId =
  | "dictating"
  | "speaking"
  | "refining"
  | "translating"
  | "booting"
  | "ready";

export interface PillModeSpec {
  id: PillModeId;
  label: string;
  hotkey: string;
  caption: string;
  motionCode: number;
  widthPt: number;
  supportsHoverTimeline: boolean;
  /** RGB 0..1 tuples for the 4 optical ribbons */
  chord: [[number, number, number], [number, number, number], [number, number, number], [number, number, number]];
  accentHex: string;
}

function hex(h: string): [number, number, number] {
  const s = h.replace("#", "");
  return [
    parseInt(s.slice(0, 2), 16) / 255,
    parseInt(s.slice(2, 4), 16) / 255,
    parseInt(s.slice(4, 6), 16) / 255,
  ];
}

export const PILL_MODES: Record<PillModeId, PillModeSpec> = {
  dictating: {
    id: "dictating",
    label: "Dictating",
    hotkey: "Hold Alt + L · Tap Alt + .",
    caption: "Mic radial ribbons · mutes system audio while you speak",
    motionCode: 1,
    widthPt: 120,
    supportsHoverTimeline: false,
    chord: [hex("#F8FAFC"), hex("#FF9E2C"), hex("#FF3B6B"), hex("#8B5CF6")],
    accentHex: "#ff9e2c",
  },
  speaking: {
    id: "speaking",
    label: "Read Aloud",
    hotkey: "Select text + Alt + R",
    caption: "Hover the pill to morph into the live timeline scrubber (Play, -1s, Skip)",
    motionCode: 0,
    widthPt: 120,
    supportsHoverTimeline: true,
    chord: [hex("#F8FAFC"), hex("#22D3EE"), hex("#34D399"), hex("#A78BFA")],
    accentHex: "#22d3ee",
  },
  refining: {
    id: "refining",
    label: "Refining",
    hotkey: "Hold Alt + M · Alt + J / N",
    caption: "4-phase prism helix · Cerebras structures outlines, lists & punctuation",
    motionCode: 2,
    widthPt: 92,
    supportsHoverTimeline: false,
    chord: [hex("#F8FAFC"), hex("#38BDF8"), hex("#E879F9"), hex("#FBBF24")],
    accentHex: "#38bdf8",
  },
  translating: {
    id: "translating",
    label: "Translating",
    hotkey: "Toggle Alt + T",
    caption: "Speak any language, paste natural English at your cursor",
    motionCode: 1,
    widthPt: 120,
    supportsHoverTimeline: false,
    chord: [hex("#F8FAFC"), hex("#14B8A6"), hex("#FBBF24"), hex("#FB7185")],
    accentHex: "#14b8a6",
  },
  booting: {
    id: "booting",
    label: "Boot Vortex",
    hotkey: "Start Menu → LocalFlow",
    caption: "Compact optical vortex collapses into emerald phosphor bloom + ready chime",
    motionCode: 10,
    widthPt: 28,
    supportsHoverTimeline: false,
    chord: [hex("#F8FAFC"), hex("#10B981"), hex("#34D399"), hex("#22D3EE")],
    accentHex: "#34d399",
  },
  ready: {
    id: "ready",
    label: "Ready",
    hotkey: "System Tray · Ready",
    caption: "Emerald phosphor wave confirms hotkeys are live, then fades away cleanly",
    motionCode: 9,
    widthPt: 116,
    supportsHoverTimeline: false,
    chord: [hex("#F8FAFC"), hex("#10B981"), hex("#34D399"), hex("#22D3EE")],
    accentHex: "#10b981",
  },
};

export const HERO_PILL_ORDER: PillModeId[] = [
  "dictating",
  "speaking",
  "refining",
  "translating",
  "booting",
];

export interface StageFrameState {
  time: number;
  pillCx: number;
  pillCy: number;
  pillScale: number;
  pillAlpha: number;
  widthPt: number;
  heightPt: number;
  hoverT: number;
  progress: number;
  motionCode: number;
  level: number;
  isPaused: boolean;
  hoverZone: number;
  cursorX: number;
  cursorY: number;
  cursorStrength: number;
  scrollProgress: number;
  ambientAlpha: number;
  fieldY: number;
  scrubPreview: number;
  bootProgress: number;
  c0: [number, number, number];
  c1: [number, number, number];
  c2: [number, number, number];
  c3: [number, number, number];
  chroma: number;
  glow: number;
  halation: number;
  grain: number;
  vignette: number;
}

export interface StageRenderer {
  backend: "webgpu" | "webgl2";
  resize(cssWidth: number, cssHeight: number, dpr: number): void;
  render(state: StageFrameState): void;
  destroy(): void;
}
