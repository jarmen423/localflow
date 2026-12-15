//! macOS overlay window configuration (floating non-activating panel via winit).

use winit::window::{Window, WindowLevel};

pub fn configure_overlay(window: &Window) {
    window.set_window_level(WindowLevel::AlwaysOnTop);
    let _ = window.set_cursor_hittest(false);
}
