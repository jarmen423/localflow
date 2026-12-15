//! Pill visual states and chromatic palette configuration.
//!
//! V1 defaults use clean Two-Tone + Pure Pearl White chords per state so every
//! state reads crisply at a peripheral glance, while still allowing all four
//! ribbons to be customized independently via `~/.localflow/pill-theme.json`.

use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::path::PathBuf;

/// All visual states the floating pill can display.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PillState {
    Hidden,
    Dictating,
    Speaking,
    Transcribing,
    Refining,
    Paused,
    Unheard,
    Done,
    Booting,
    Ready,
    Error,
    WakeArmed,
    Translating,
}

impl PillState {
    /// Stable lowercase key used in `pill-theme.json` and IPC commands.
    pub fn key(self) -> &'static str {
        match self {
            Self::Hidden => "hidden",
            Self::Dictating => "dictating",
            Self::Speaking => "speaking",
            Self::Transcribing => "transcribing",
            Self::Refining => "refining",
            Self::Paused => "paused",
            Self::Unheard => "unheard",
            Self::Done => "done",
            Self::Booting => "booting",
            Self::Ready => "ready",
            Self::Error => "error",
            Self::WakeArmed => "wake_armed",
            Self::Translating => "translating",
        }
    }

    /// Shader motion profile index read by `shader.wgsl`:
    /// 0 = TTS flow, 1 = Mic radial, 2 = Refining prism, 3 = Paused,
    /// 4 = Unheard pearls, 5 = Transcribing scan, 6 = Done pulse, 7 = Error alert,
    /// 8 = Wake armed calm breath, 9 = Ready morph + green phosphor bloom,
    /// 10 = Booting compact loading vortex.
    pub fn motion_code(self) -> f32 {
        match self {
            Self::Speaking => 0.0,
            Self::Dictating | Self::Translating => 1.0,
            Self::Refining => 2.0,
            Self::Paused => 3.0,
            Self::Unheard => 4.0,
            Self::Transcribing => 5.0,
            Self::Done => 6.0,
            Self::Error => 7.0,
            Self::WakeArmed => 8.0,
            Self::Ready => 9.0,
            Self::Booting => 10.0,
            Self::Hidden => 0.0,
        }
    }

    /// Resting (unhovered) capsule width in logical points.
    pub fn default_width(self) -> f32 {
        match self {
            Self::Dictating | Self::Speaking | Self::Translating => 120.0,
            Self::Ready => 116.0,
            Self::Paused => 104.0,
            Self::Done | Self::Error => 96.0,
            Self::Transcribing | Self::Refining => 88.0,
            Self::Unheard | Self::WakeArmed => 74.0,
            Self::Booting => 26.0,
            Self::Hidden => 64.0,
        }
    }

    /// Whether hovering the pill should morph it into the interactive playback timeline.
    pub fn supports_timeline_hover(self) -> bool {
        matches!(self, Self::Speaking | Self::Paused)
    }

    /// Whether hovering/clicking the pill triggers an interactive action (e.g. play unheard).
    pub fn is_interactive(self) -> bool {
        matches!(self, Self::Speaking | Self::Paused | Self::Unheard)
    }
}

/// Four-ribbon RGB color chord (`[r, g, b]` in `0.0..=1.0`).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct RibbonChord {
    pub ribbons: [[f32; 3]; 4],
}

impl RibbonChord {
    pub fn from_hex(hexes: [&str; 4]) -> Self {
        Self {
            ribbons: [
                parse_hex_rgb(hexes[0]).unwrap_or([0.97, 0.98, 0.99]),
                parse_hex_rgb(hexes[1]).unwrap_or([0.13, 0.83, 0.93]),
                parse_hex_rgb(hexes[2]).unwrap_or([0.20, 0.83, 0.60]),
                parse_hex_rgb(hexes[3]).unwrap_or([0.05, 0.65, 0.91]),
            ],
        }
    }
}

/// Parse `#RRGGBB` into normalized sRGB `[0..1; 3]`.
pub fn parse_hex_rgb(hex: &str) -> Option<[f32; 3]> {
    let s = hex.trim().strip_prefix('#').unwrap_or(hex.trim());
    if s.len() != 6 {
        return None;
    }
    let r = u8::from_str_radix(&s[0..2], 16).ok()? as f32 / 255.0;
    let g = u8::from_str_radix(&s[2..4], 16).ok()? as f32 / 255.0;
    let b = u8::from_str_radix(&s[4..6], 16).ok()? as f32 / 255.0;
    Some([r, g, b])
}

/// Optional JSON theme file stored at `~/.localflow/pill-theme.json`.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct PillThemeFile {
    pub ribbon_count: u8,
    pub chroma: f32,
    pub glow: f32,
    pub position: String,
    pub states: HashMap<String, [String; 4]>,
}

impl Default for PillThemeFile {
    fn default() -> Self {
        Self {
            ribbon_count: 4,
            chroma: 1.25, // Vivid default
            glow: 1.15,   // Subtle extra phosphor glow
            position: "bottom".to_string(),
            states: HashMap::new(),
        }
    }
}

/// Resolved runtime theme with fast lookup for every `PillState`.
#[derive(Debug, Clone)]
pub struct PillTheme {
    pub ribbon_count: f32,
    pub chroma: f32,
    pub glow: f32,
    pub position_top: bool,
    overrides: HashMap<String, RibbonChord>,
}

impl Default for PillTheme {
    fn default() -> Self {
        Self::from_file(&PillThemeFile::default())
    }
}

impl PillTheme {
    /// Default location: `~/.localflow/pill-theme.json`.
    pub fn default_path() -> Option<PathBuf> {
        let home = std::env::var_os("USERPROFILE").or_else(|| std::env::var_os("HOME"))?;
        Some(PathBuf::from(home).join(".localflow").join("pill-theme.json"))
    }

    /// Load theme from disk if present, falling back gracefully to V1 Two-Tone defaults.
    pub fn load_default() -> Self {
        let Some(path) = Self::default_path() else {
            return Self::default();
        };
        Self::load_from_path(&path)
    }

    pub fn load_from_path(path: &PathBuf) -> Self {
        let Ok(raw) = std::fs::read_to_string(path) else {
            return Self::default();
        };
        let Ok(file) = serde_json::from_str::<PillThemeFile>(&raw) else {
            return Self::default();
        };
        Self::from_file(&file)
    }

    pub fn from_file(file: &PillThemeFile) -> Self {
        let mut overrides = HashMap::new();
        for (k, hexes) in &file.states {
            let chord = RibbonChord::from_hex([
                hexes[0].as_str(),
                hexes[1].as_str(),
                hexes[2].as_str(),
                hexes[3].as_str(),
            ]);
            overrides.insert(k.to_ascii_lowercase(), chord);
        }
        Self {
            ribbon_count: file.ribbon_count.clamp(2, 4) as f32,
            chroma: file.chroma.clamp(0.3, 1.8),
            glow: file.glow.clamp(0.4, 2.0),
            position_top: file.position.eq_ignore_ascii_case("top"),
            overrides,
        }
    }

    /// Resolve the 4-ribbon chord for a given state (user override > V1 Two-Tone default).
    pub fn chord_for(&self, state: PillState) -> RibbonChord {
        if let Some(custom) = self.overrides.get(state.key()) {
            return *custom;
        }
        default_v1_two_tone_chord(state)
    }
}

/// Curated 4-ribbon optical chord defaults:
/// Pure Pearl White lead + 3 harmoniously balanced jewel tones per state,
/// with every slot independently customizable via `--color-picker` / `pill-theme.json`.
pub fn default_v1_two_tone_chord(state: PillState) -> RibbonChord {
    match state {
        // Ember Prism: Pearl White · Amber · Electric Coral · Iridescent Violet (you speaking)
        PillState::Dictating => RibbonChord::from_hex(["#F8FAFC", "#FF9E2C", "#FF3B6B", "#8B5CF6"]),
        // Aurora Chord: Pearl White · Glacial Cyan · Emerald Mint · Soft Violet (TTS playback)
        PillState::Speaking => RibbonChord::from_hex(["#F8FAFC", "#22D3EE", "#34D399", "#A78BFA"]),
        // Pearl Spectrum: Pearl White · Champagne Gold · Ice Sky · Soft Rose (STT transcribing)
        PillState::Transcribing => RibbonChord::from_hex(["#F8FAFC", "#FDE68A", "#7DD3FC", "#FDA4AF"]),
        // Optical Prism: Pearl White · Electric Sky · Orchid · Molten Gold (LLM refining)
        PillState::Refining => RibbonChord::from_hex(["#F8FAFC", "#38BDF8", "#E879F9", "#FBBF24"]),
        // Suspended Gold: Pearl White · Warm Amber · Deep Indigo · Pale Gold (TTS paused)
        PillState::Paused => RibbonChord::from_hex(["#F8FAFC", "#F59E0B", "#6366F1", "#FDE047"]),
        // Night Beacon: Pearl White · Sapphire · Glacial Teal · Soft Violet (unheard clips)
        PillState::Unheard => RibbonChord::from_hex(["#F8FAFC", "#3B82F6", "#2DD4BF", "#A78BFA"]),
        // Emerald Flare: Pearl White · Emerald · Aqua · Gold Spark (done / pasted)
        PillState::Done => RibbonChord::from_hex(["#F8FAFC", "#10B981", "#22D3EE", "#FDE047"]),
        // Ready Ignition / Booting Vortex: Pearl White · Emerald Phosphor · Mint · Glacial Cyan
        PillState::Booting | PillState::Ready => {
            RibbonChord::from_hex(["#F8FAFC", "#10B981", "#34D399", "#22D3EE"])
        }
        // Crimson Alert: Pearl White · Crimson · Amber · Rose (error / saved for recovery)
        PillState::Error => RibbonChord::from_hex(["#F8FAFC", "#F43F5E", "#FB923C", "#EC4899"]),
        // Quiet Sentinel: Pearl White · Ice Cyan · Indigo · Silver (wake-word armed)
        PillState::WakeArmed => RibbonChord::from_hex(["#F8FAFC", "#38BDF8", "#818CF8", "#94A3B8"]),
        // Horizon Shift: Pearl White · Electric Teal · Warm Gold · Coral (translate dictation)
        PillState::Translating => RibbonChord::from_hex(["#F8FAFC", "#14B8A6", "#FBBF24", "#FB7185"]),
        PillState::Hidden => RibbonChord::from_hex(["#F8FAFC", "#22D3EE", "#34D399", "#A78BFA"]),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_hex_with_and_without_hash() {
        let a = parse_hex_rgb("#FF8000").unwrap();
        let b = parse_hex_rgb("ff8000").unwrap();
        assert!((a[0] - 1.0).abs() < 1e-4);
        assert!((a[1] - (128.0 / 255.0)).abs() < 1e-4);
        assert_eq!(a, b);
        assert!(parse_hex_rgb("nope").is_none());
    }

    #[test]
    fn custom_theme_override_replaces_only_targeted_state() {
        let mut file = PillThemeFile::default();
        file.states.insert(
            "speaking".into(),
            [
                "#FFFFFF".into(),
                "#FF0000".into(),
                "#00FF00".into(),
                "#0000FF".into(),
            ],
        );
        let theme = PillTheme::from_file(&file);
        assert_eq!(theme.chord_for(PillState::Speaking).ribbons[1], [1.0, 0.0, 0.0]);
        assert_eq!(
            theme.chord_for(PillState::Dictating),
            default_v1_two_tone_chord(PillState::Dictating)
        );
    }
}
