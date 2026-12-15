//! Pure fixed-step physics, state morphing, and timeline hover hit-testing.
//!
//! Completely decoupled from `wgpu` and OS windowing so every animation curve
//! and timeline hit-zone can be tested deterministically with `cargo test`.

use crate::protocol::PillAction;
use crate::state::{PillState, PillTheme};

/// Logical point dimensions of the transparent overlay canvas.
/// Generous padding prevents contact/ambient shadows from ever clipping.
pub const WINDOW_WIDTH_PT: f32 = 256.0;
pub const WINDOW_HEIGHT_PT: f32 = 84.0;

pub const REST_HEIGHT_PT: f32 = 26.0;
pub const HOVER_WIDTH_PT: f32 = 204.0;
pub const HOVER_HEIGHT_PT: f32 = 34.0;

/// Horizontal geometry (in logical pt from capsule center) of the hovered TTS timeline.
pub const BTN_PAUSE_X: f32 = -80.0;
pub const RAIL_LEFT_X: f32 = -58.0;
pub const RAIL_RIGHT_X: f32 = 44.0;
pub const BTN_BACK1S_X: f32 = 64.0;
pub const BTN_SKIP_X: f32 = 84.0;

/// Interactive zones on the hovered TTS timeline.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum HoverZone {
    None = 0,
    PlayPause = 1,
    ScrubRail = 2,
    Back1s = 3,
    Skip = 4,
}

/// GPU-aligned uniform payload (`384` bytes, all `vec4` aligned for WGSL).
#[repr(C)]
#[derive(Debug, Copy, Clone, bytemuck::Pod, bytemuck::Zeroable)]
pub struct PillUniforms {
    pub screen: [f32; 4],     // res_x, res_y, dpr, scale
    pub geom: [f32; 4],       // width_pt, height_pt, opacity, hover_t
    pub timing: [f32; 4],     // time_s, level, progress, motion_code
    pub flags: [f32; 4],      // is_paused, unheard_count, hover_x_pt, hover_zone
    pub ribbon0: [f32; 4],    // r, g, b, chroma
    pub ribbon1: [f32; 4],    // r, g, b, glow
    pub ribbon2: [f32; 4],    // r, g, b, ribbon_count
    pub ribbon3: [f32; 4],    // r, g, b, scrub_preview (-1 when inactive)
    pub hist: [[f32; 4]; 16], // 64 rolling voice amplitude samples
}

pub struct PillSim {
    pub state: PillState,
    pub theme: PillTheme,
    pub target_level: f32,
    pub level: f32,
    level_vel: f32,

    pub progress: f32,
    pub unheard_count: u32,
    pub time_s: f32,

    pub width_pt: f32,
    pub height_pt: f32,
    pub opacity: f32,

    pub hovered: bool,
    pub dragging_rail: bool,
    pub hover_t: f32,
    pub hover_x_pt: f32,
    pub hover_zone: HoverZone,

    pub colors: [[f32; 3]; 4],
    hist: [f32; 64],
    accum_dt: f32,

    /// Optional auto-hide countdown (used for brief `Done` / `Ready` / `Error` flashes).
    auto_hide_remaining: Option<f32>,
    /// Total duration of the current timed state (for normalized `0..1` intro/outro shaders).
    auto_hide_total: f32,
    /// Seconds elapsed since entering the current `PillState`.
    state_elapsed: f32,
    /// True when `Ready` transitioned seamlessly out of `Booting` (skips fade-in blink).
    ready_from_booting: bool,
    /// Last live external amplitude timestamp so we fall back gently if silent.
    last_level_time: f32,
}

impl PillSim {
    pub fn new(theme: PillTheme) -> Self {
        let initial = PillState::Hidden;
        let chord = theme.chord_for(initial);
        Self {
            state: initial,
            theme,
            target_level: 0.0,
            level: 0.0,
            level_vel: 0.0,
            progress: 0.0,
            unheard_count: 0,
            time_s: 0.0,
            width_pt: initial.default_width(),
            height_pt: REST_HEIGHT_PT,
            opacity: 0.0,
            hovered: false,
            dragging_rail: false,
            hover_t: 0.0,
            hover_x_pt: 0.0,
            hover_zone: HoverZone::None,
            colors: chord.ribbons,
            hist: [0.0; 64],
            accum_dt: 0.0,
            auto_hide_remaining: None,
            auto_hide_total: 1.55,
            state_elapsed: 0.0,
            ready_from_booting: false,
            last_level_time: -10.0,
        }
    }

    pub fn set_state(
        &mut self,
        state: PillState,
        level: Option<f32>,
        progress: Option<f32>,
        unheard: Option<u32>,
        duration_ms: Option<u64>,
    ) {
        let prev_state = self.state;
        let state_changed = prev_state != state;
        self.state = state;
        if state_changed || state == PillState::Ready {
            self.state_elapsed = 0.0;
        }
        if let Some(l) = level {
            self.set_level(l, progress);
        } else if let Some(p) = progress {
            self.progress = p.clamp(0.0, 1.0);
        }
        if let Some(u) = unheard {
            self.unheard_count = u;
        }
        let from_boot = prev_state == PillState::Booting && state == PillState::Ready;
        self.ready_from_booting = from_boot;

        let effective_ms = duration_ms.or_else(|| {
            if state == PillState::Ready {
                Some(if from_boot { 1100 } else { 1450 })
            } else {
                None
            }
        });
        self.auto_hide_remaining = effective_ms.map(|ms| (ms as f32) / 1000.0);
        self.auto_hide_total = effective_ms.map(|ms| (ms as f32) / 1000.0).unwrap_or(1.45).max(0.2);

        if state == PillState::Booting {
            self.width_pt = REST_HEIGHT_PT;
            self.height_pt = REST_HEIGHT_PT;
            self.colors = self.theme.chord_for(PillState::Booting).ribbons;
        } else if state == PillState::Ready {
            // Keep tight circular vortex orb when fresh or already booting, then morph into pill.
            if !from_boot {
                self.width_pt = REST_HEIGHT_PT;
                self.height_pt = REST_HEIGHT_PT;
            } else {
                // Start seamlessly right at the morph-to-pill transition (skip initial fade-in).
                self.state_elapsed = self.auto_hide_total * 0.14;
                if let Some(rem) = &mut self.auto_hide_remaining {
                    *rem = (self.auto_hide_total - self.state_elapsed).max(0.2);
                }
            }
            self.colors = self.theme.chord_for(PillState::Ready).ribbons;
        }

        if !state.supports_timeline_hover() {
            self.dragging_rail = false;
            self.hover_zone = HoverZone::None;
        }
    }

    pub fn set_level(&mut self, level: f32, progress: Option<f32>) {
        self.target_level = level.clamp(0.0, 1.0);
        self.last_level_time = self.time_s;
        if let Some(p) = progress {
            self.progress = p.clamp(0.0, 1.0);
        }
    }

    /// Update pointer position (in logical pt relative to capsule center).
    pub fn update_pointer(&mut self, inside_capsule: bool, local_x_pt: f32) {
        self.hovered = inside_capsule || self.dragging_rail;
        self.hover_x_pt = local_x_pt;
        if !self.hovered || !self.state.supports_timeline_hover() {
            self.hover_zone = HoverZone::None;
            return;
        }
        if self.dragging_rail {
            self.hover_zone = HoverZone::ScrubRail;
            return;
        }
        self.hover_zone = hit_test_timeline_zone(local_x_pt);
    }

    /// Handle left mouse press inside the hovered pill.
    pub fn on_pointer_down(&mut self, local_x_pt: f32) -> Option<PillAction> {
        if self.state == PillState::Unheard {
            return Some(PillAction::PlayUnheard);
        }
        if !self.state.supports_timeline_hover() {
            return None;
        }
        match hit_test_timeline_zone(local_x_pt) {
            HoverZone::PlayPause => Some(PillAction::TogglePause),
            HoverZone::ScrubRail => {
                self.dragging_rail = true;
                let pct = rail_x_to_pct(local_x_pt);
                self.progress = pct;
                Some(PillAction::SeekPct { value: pct })
            }
            HoverZone::Back1s => Some(PillAction::SeekRel { seconds: -1.0 }),
            HoverZone::Skip => Some(PillAction::Skip),
            HoverZone::None => None,
        }
    }

    /// Handle pointer drag while scrubbing the timeline rail.
    pub fn on_pointer_drag(&mut self, local_x_pt: f32) -> Option<PillAction> {
        if !self.dragging_rail || !self.state.supports_timeline_hover() {
            return None;
        }
        let pct = rail_x_to_pct(local_x_pt);
        if (pct - self.progress).abs() >= 0.008 {
            self.progress = pct;
            return Some(PillAction::SeekPct { value: pct });
        }
        None
    }

    pub fn on_pointer_up(&mut self) {
        self.dragging_rail = false;
    }

    /// Scroll wheel over the hovered TTS pill nudges playback by +-1 second.
    pub fn on_scroll(&mut self, delta_y: f32) -> Option<PillAction> {
        if !self.state.supports_timeline_hover() || !self.hovered || delta_y.abs() < 0.01 {
            return None;
        }
        let seconds = if delta_y > 0.0 { 1.0 } else { -1.0 };
        Some(PillAction::SeekRel { seconds })
    }

    /// Advance fixed-step 120 Hz simulation.
    pub fn tick(&mut self, dt_s: f32) {
        let clamped = dt_s.clamp(0.0, 0.05);
        self.accum_dt += clamped;
        const STEP: f32 = 1.0 / 120.0;
        while self.accum_dt >= STEP {
            self.step_fixed(STEP);
            self.accum_dt -= STEP;
        }
    }

    fn step_fixed(&mut self, dt: f32) {
        self.time_s += dt;
        self.state_elapsed += dt;

        if let Some(rem) = &mut self.auto_hide_remaining {
            *rem -= dt;
            if *rem <= 0.0 {
                self.auto_hide_remaining = None;
                self.state = PillState::Hidden;
            }
        }

        // If speaking/dictating without recent audio level packets, gently decay toward calm baseline.
        let effective_target = if self.time_s - self.last_level_time > 0.35 {
            match self.state {
                PillState::Speaking | PillState::Dictating | PillState::Translating => {
                    // Subtle alive cadence when player doesn't emit per-frame RMS
                    let t = self.time_s;
                    let syl = 0.34
                        + 0.22 * (t * 8.4).sin()
                        + 0.16 * (t * 14.2 + 1.1).sin()
                        + 0.10 * (t * 21.0).cos();
                    syl.clamp(0.10, 0.72)
                }
                PillState::Refining | PillState::Transcribing => 0.30,
                _ => 0.04,
            }
        } else {
            self.target_level
        };

        // Critically-damped spring on audio envelope
        let omega = 28.0_f32;
        let acc = omega * omega * (effective_target - self.level) - 2.0 * 0.85 * omega * self.level_vel;
        self.level_vel += acc * dt;
        self.level = (self.level + self.level_vel * dt).clamp(0.0, 1.0);

        // Shift amplitude history ring
        self.hist.copy_within(0..63, 1);
        self.hist[0] = self.level;

        // Hover timeline morph spring
        let want_hover = if self.hovered && self.state.supports_timeline_hover() {
            1.0
        } else {
            0.0
        };
        self.hover_t += (want_hover - self.hover_t) * (dt * 14.0).min(1.0);

        // Capsule geometry + visibility morph
        let (target_w, target_h, target_alpha) = if self.state == PillState::Booting {
            let fade_in = (self.state_elapsed / 0.14).clamp(0.0, 1.0);
            (REST_HEIGHT_PT, REST_HEIGHT_PT, fade_in)
        } else if self.state == PillState::Ready {
            // Swirl orb (26x26) smoothly elongates into the full pill capsule as the vortex settles.
            let p = (self.state_elapsed / self.auto_hide_total).clamp(0.0, 1.0);
            let t_morph = ((p - 0.16) / 0.34).clamp(0.0, 1.0);
            let ease = 1.0 - (1.0 - t_morph).powi(3);
            let w = REST_HEIGHT_PT + (self.state.default_width() - REST_HEIGHT_PT) * ease;
            let fade_out = 1.0 - ((p - 0.84) / 0.16).clamp(0.0, 1.0);
            let fade_in = if self.ready_from_booting {
                1.0
            } else {
                (p / 0.10).clamp(0.0, 1.0)
            };
            (w, REST_HEIGHT_PT, fade_in * fade_out)
        } else {
            let w = self.state.default_width() * (1.0 - self.hover_t) + HOVER_WIDTH_PT * self.hover_t;
            let h = REST_HEIGHT_PT * (1.0 - self.hover_t) + HOVER_HEIGHT_PT * self.hover_t;
            let a = if self.state == PillState::Hidden { 0.0 } else { 1.0 };
            (w, h, a)
        };

        let k_geom = (dt * 15.0).min(1.0);
        self.width_pt += (target_w - self.width_pt) * k_geom;
        self.height_pt += (target_h - self.height_pt) * k_geom;
        let k_alpha = if matches!(self.state, PillState::Ready | PillState::Booting) {
            (dt * 24.0).min(1.0)
        } else {
            (dt * 14.0).min(1.0)
        };
        self.opacity += (target_alpha - self.opacity) * k_alpha;

        // Smooth chromatic transition toward active state's 4-ribbon chord
        let chord = self.theme.chord_for(self.state);
        let k_col = (dt * 9.0).min(1.0);
        for i in 0..4 {
            for c in 0..3 {
                self.colors[i][c] += (chord.ribbons[i][c] - self.colors[i][c]) * k_col;
            }
        }
    }

    /// True once completely hidden and faded out (can sleep the window / drop redraw rate).
    pub fn is_fully_hidden(&self) -> bool {
        self.state == PillState::Hidden && self.opacity < 0.005
    }

    /// Build GPU-ready uniform payload for the current frame.
    pub fn uniforms(&self, res_x: f32, res_y: f32, dpr: f32) -> PillUniforms {
        let mut hist_packed = [[0.0f32; 4]; 16];
        for i in 0..16 {
            hist_packed[i] = [
                self.hist[i * 4],
                self.hist[i * 4 + 1],
                self.hist[i * 4 + 2],
                self.hist[i * 4 + 3],
            ];
        }
        let scrub_preview = if self.hover_zone == HoverZone::ScrubRail && self.hover_t > 0.25 {
            rail_x_to_pct(self.hover_x_pt)
        } else {
            -1.0
        };
        let effective_progress = if self.state == PillState::Ready {
            (self.state_elapsed / self.auto_hide_total).clamp(0.0, 1.0)
        } else {
            self.progress
        };
        PillUniforms {
            screen: [res_x, res_y, dpr, 1.0],
            geom: [self.width_pt, self.height_pt, self.opacity, self.hover_t],
            timing: [self.time_s, self.level, effective_progress, self.state.motion_code()],
            flags: [
                if self.state == PillState::Paused { 1.0 } else { 0.0 },
                self.unheard_count.min(4) as f32,
                self.hover_x_pt,
                (self.hover_zone as u32) as f32,
            ],
            ribbon0: [self.colors[0][0], self.colors[0][1], self.colors[0][2], self.theme.chroma],
            ribbon1: [self.colors[1][0], self.colors[1][1], self.colors[1][2], self.theme.glow],
            ribbon2: [self.colors[2][0], self.colors[2][1], self.colors[2][2], self.theme.ribbon_count],
            ribbon3: [self.colors[3][0], self.colors[3][1], self.colors[3][2], scrub_preview],
            hist: hist_packed,
        }
    }
}

/// Map a logical x coordinate (pt from center) inside the hovered TTS pill to its control zone.
pub fn hit_test_timeline_zone(local_x_pt: f32) -> HoverZone {
    if (local_x_pt - BTN_PAUSE_X).abs() <= 14.0 {
        HoverZone::PlayPause
    } else if local_x_pt >= RAIL_LEFT_X - 4.0 && local_x_pt <= RAIL_RIGHT_X + 4.0 {
        HoverZone::ScrubRail
    } else if (local_x_pt - BTN_BACK1S_X).abs() <= 11.0 {
        HoverZone::Back1s
    } else if (local_x_pt - BTN_SKIP_X).abs() <= 12.0 {
        HoverZone::Skip
    } else {
        HoverZone::None
    }
}

pub fn rail_x_to_pct(local_x_pt: f32) -> f32 {
    ((local_x_pt - RAIL_LEFT_X) / (RAIL_RIGHT_X - RAIL_LEFT_X)).clamp(0.0, 1.0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hover_expands_only_during_tts_states() {
        let mut sim = PillSim::new(PillTheme::default());
        sim.set_state(PillState::Dictating, Some(0.5), None, None, None);
        sim.update_pointer(true, 0.0);
        for _ in 0..30 {
            sim.tick(0.016);
        }
        assert!(sim.hover_t < 0.01, "dictating pill should stay click-through and compact");

        sim.set_state(PillState::Speaking, Some(0.5), Some(0.4), None, None);
        sim.update_pointer(true, 0.0);
        for _ in 0..40 {
            sim.tick(0.016);
        }
        assert!(sim.hover_t > 0.95, "speaking pill should morph into timeline on hover");
        assert!(sim.width_pt > 195.0);
    }

    #[test]
    fn timeline_hit_zones_and_actions() {
        let mut sim = PillSim::new(PillTheme::default());
        sim.set_state(PillState::Speaking, None, Some(0.25), None, None);
        assert!(matches!(sim.on_pointer_down(BTN_PAUSE_X), Some(PillAction::TogglePause)));
        assert!(matches!(sim.on_pointer_down(BTN_BACK1S_X), Some(PillAction::SeekRel { seconds }) if (seconds + 1.0).abs() < 1e-4));
        assert!(matches!(sim.on_pointer_down(BTN_SKIP_X), Some(PillAction::Skip)));
        let mid = (RAIL_LEFT_X + RAIL_RIGHT_X) * 0.5;
        assert!(matches!(sim.on_pointer_down(mid), Some(PillAction::SeekPct { value }) if (value - 0.5).abs() < 1e-3));
    }

    #[test]
    fn scroll_wheel_nudges_by_one_second() {
        let mut sim = PillSim::new(PillTheme::default());
        sim.set_state(PillState::Speaking, None, Some(0.5), None, None);
        sim.update_pointer(true, 0.0);
        assert!(matches!(sim.on_scroll(-1.0), Some(PillAction::SeekRel { seconds }) if seconds == -1.0));
        assert!(matches!(sim.on_scroll(1.0), Some(PillAction::SeekRel { seconds }) if seconds == 1.0));
    }

    #[test]
    fn ready_state_morphs_from_orb_to_pill_and_auto_hides() {
        let mut sim = PillSim::new(PillTheme::default());
        sim.set_state(PillState::Ready, None, None, None, Some(1500));
        assert!((sim.width_pt - REST_HEIGHT_PT).abs() < 1.0);

        // Mid-animation (~0.8s): expanded into full capsule and visible
        for _ in 0..50 {
            sim.tick(0.016);
        }
        assert_eq!(sim.state, PillState::Ready);
        assert!(sim.width_pt > 100.0, "Ready pill should elongate into capsule: {}", sim.width_pt);
        assert!(sim.opacity > 0.8);

        // After full duration + fade-out: hidden cleanly
        for _ in 0..90 {
            sim.tick(0.016);
        }
        assert_eq!(sim.state, PillState::Hidden);
        assert!(sim.is_fully_hidden());
    }

    #[test]
    fn booting_transitions_seamlessly_into_ready_without_opacity_blink() {
        let mut sim = PillSim::new(PillTheme::default());
        sim.set_state(PillState::Booting, None, None, None, None);
        for _ in 0..25 {
            sim.tick(0.016);
        }
        assert_eq!(sim.state, PillState::Booting);
        assert!(sim.opacity > 0.9);
        assert!((sim.width_pt - REST_HEIGHT_PT).abs() < 1.0);

        sim.set_state(PillState::Ready, None, None, None, Some(1000));
        sim.tick(0.016);
        assert!(sim.opacity > 0.9, "Booting -> Ready should not fade back to 0");
    }
}
