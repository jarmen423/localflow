//! Thin OS-specific overlay window helpers (Windows, Linux, macOS).
//!
//! Keeps all platform FFI isolated behind four tiny functions so the rest of
//! `localflow-pill` stays 100% portable Rust.

use winit::dpi::PhysicalPosition;
use winit::window::Window;

#[cfg(target_os = "windows")]
mod windows;
#[cfg(target_os = "linux")]
mod linux;
#[cfg(target_os = "macos")]
mod macos;

/// Configure a newly created frameless transparent window as a non-activating
/// floating HUD overlay (no taskbar icon, no Alt-Tab entry, no OS shadow frame).
pub fn configure_overlay(window: &Window) {
    #[cfg(target_os = "windows")]
    windows::configure_overlay(window);

    #[cfg(target_os = "linux")]
    linux::configure_overlay(window);

    #[cfg(target_os = "macos")]
    macos::configure_overlay(window);
}

/// Toggle whether mouse events pass straight through the window to apps below.
/// On TTS hover we temporarily disable click-through (while keeping non-activating)
/// so the user can pause, scrub the timeline, or wheel-seek without losing focus.
pub fn set_click_through(window: &Window, pass_through: bool) {
    #[cfg(target_os = "windows")]
    windows::set_click_through(window, pass_through);

    #[cfg(not(target_os = "windows"))]
    {
        let _ = window.set_cursor_hittest(!pass_through);
    }
}

/// Return cursor position in logical points relative to the window's center,
/// if available even while click-through is enabled (used to wake the hover timeline).
pub fn cursor_relative_to_center_pt(window: &Window) -> Option<(f32, f32)> {
    #[cfg(target_os = "windows")]
    {
        windows::cursor_relative_to_center_pt(window)
    }

    #[cfg(not(target_os = "windows"))]
    {
        let _ = window;
        None
    }
}

/// Place the pill centered horizontally near the bottom (or top) of the primary monitor.
pub fn position_overlay(window: &Window, place_at_top: bool) {
    let Some(monitor) = window
        .current_monitor()
        .or_else(|| window.primary_monitor())
    else {
        return;
    };
    let scale = monitor.scale_factor();
    let mon_pos = monitor.position();
    let mon_size = monitor.size();
    let win_size = window.outer_size();

    let x = mon_pos.x + (mon_size.width as i32 - win_size.width as i32) / 2;
    let margin = if place_at_top {
        (14.0 * scale) as i32
    } else {
        (56.0 * scale) as i32
    };
    let y = if place_at_top {
        mon_pos.y + margin
    } else {
        mon_pos.y + mon_size.height as i32 - win_size.height as i32 - margin
    };
    window.set_outer_position(PhysicalPosition::new(x, y));
}
