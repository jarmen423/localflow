//! `localflow-pill` — lightweight cross-platform GPU shader HUD.
//!
//! Usage:
//!   localflow-pill                   # reads NDJSON commands on stdin, emits actions on stdout
//!   localflow-pill --port 47821      # also listen on 127.0.0.1:47821 for live theme reload
//!   localflow-pill --demo            # cycle through states on screen for visual testing

mod platform;
mod protocol;
mod renderer;
mod sim;
mod state;

use protocol::{emit_action, spawn_stdin_reader, spawn_tcp_listener, PillCommand};
use renderer::PillRenderer;
use sim::{PillSim, WINDOW_HEIGHT_PT, WINDOW_WIDTH_PT};
use state::{PillState, PillTheme};
use std::sync::mpsc::{self, Receiver};
use std::sync::Arc;
use std::time::{Duration, Instant};
use winit::application::ApplicationHandler;
use winit::dpi::LogicalSize;
use winit::event::{ElementState, MouseButton, MouseScrollDelta, WindowEvent};
use winit::event_loop::{ActiveEventLoop, ControlFlow, EventLoop, EventLoopProxy};
use winit::window::{Window, WindowId, WindowLevel};

#[derive(Debug, Clone, Copy)]
enum UserEvent {
    Wake,
}

struct CliArgs {
    demo: bool,
    booting: bool,
    tcp_port: Option<u16>,
    position_top: Option<bool>,
}

fn parse_args() -> CliArgs {
    let mut args = std::env::args().skip(1);
    let mut demo = false;
    let mut booting = false;
    let mut tcp_port = Some(47821u16);
    let mut position_top = None;
    while let Some(a) = args.next() {
        match a.as_str() {
            "--demo" => demo = true,
            "--booting" => booting = true,
            "--no-tcp" => tcp_port = None,
            "--port" => {
                if let Some(p) = args.next().and_then(|s| s.parse::<u16>().ok()) {
                    tcp_port = Some(p);
                }
            }
            "--top" => position_top = Some(true),
            "--bottom" => position_top = Some(false),
            _ => {}
        }
    }
    CliArgs {
        demo,
        booting,
        tcp_port,
        position_top,
    }
}

struct PillApp {
    args: CliArgs,
    rx: Receiver<PillCommand>,
    sim: PillSim,
    window: Option<Arc<Window>>,
    renderer: Option<PillRenderer>,
    click_through: bool,
    window_visible: bool,
    last_frame: Instant,
    next_frame: Instant,
    demo_start: Instant,
    cursor_local_pt: (f32, f32),
}

impl PillApp {
    fn new(args: CliArgs, rx: Receiver<PillCommand>) -> Self {
        let mut theme = PillTheme::load_default();
        if let Some(top) = args.position_top {
            theme.position_top = top;
        }
        let mut sim = PillSim::new(theme);
        if args.demo {
            sim.set_state(PillState::Ready, None, None, None, Some(1800));
        } else if args.booting {
            sim.set_state(PillState::Booting, None, None, None, None);
        }
        let now = Instant::now();
        Self {
            args,
            rx,
            sim,
            window: None,
            renderer: None,
            click_through: true,
            window_visible: false,
            last_frame: now,
            next_frame: now,
            demo_start: now,
            cursor_local_pt: (0.0, 0.0),
        }
    }

    fn drain_commands(&mut self, event_loop: &ActiveEventLoop) {
        while let Ok(cmd) = self.rx.try_recv() {
            match cmd {
                PillCommand::State {
                    state,
                    level,
                    progress,
                    unheard,
                    duration_ms,
                } => {
                    self.sim.set_state(state, level, progress, unheard, duration_ms);
                }
                PillCommand::Level { level, progress } => {
                    self.sim.set_level(level, progress);
                }
                PillCommand::ReloadTheme => {
                    let top = self.args.position_top;
                    let mut theme = PillTheme::load_default();
                    if let Some(t) = top {
                        theme.position_top = t;
                    }
                    let pos_changed = theme.position_top != self.sim.theme.position_top;
                    self.sim.theme = theme;
                    if pos_changed {
                        if let Some(win) = &self.window {
                            platform::position_overlay(win, self.sim.theme.position_top);
                        }
                    }
                }
                PillCommand::PreviewTheme { theme } => {
                    let mut resolved = PillTheme::from_file(&theme);
                    if let Some(t) = self.args.position_top {
                        resolved.position_top = t;
                    }
                    self.sim.theme = resolved;
                }
                PillCommand::Quit => {
                    event_loop.exit();
                }
            }
        }
    }

    fn update_demo(&mut self) {
        if !self.args.demo {
            return;
        }
        let elapsed = self.demo_start.elapsed().as_secs_f32();
        if elapsed < 2.2 {
            // Showcase the startup swirl -> emerald phosphor ignition at the start of --demo.
            return;
        }
        let cycle = [
            PillState::Speaking,
            PillState::Dictating,
            PillState::Refining,
            PillState::Paused,
            PillState::Unheard,
            PillState::Transcribing,
        ];
        let idx = (((elapsed - 2.2) / 4.5) as usize) % cycle.len();
        let st = cycle[idx];
        if st != self.sim.state {
            self.sim
                .set_state(st, None, Some((elapsed * 0.08).fract()), Some(2), None);
        } else if st == PillState::Speaking {
            self.sim.progress = (elapsed * 0.08).fract();
        }
    }

    fn sync_hover_and_visibility(&mut self) {
        let Some(win) = &self.window else { return };

        let want_visible = !self.sim.is_fully_hidden();
        if want_visible != self.window_visible {
            self.window_visible = want_visible;
            win.set_visible(want_visible);
            if want_visible {
                platform::position_overlay(win, self.sim.theme.position_top);
            }
        }
        if !want_visible {
            return;
        }

        // Poll OS cursor even while click-through is enabled so hovering activates the TTS timeline.
        if let Some((cx, cy)) = platform::cursor_relative_to_center_pt(win) {
            self.cursor_local_pt = (cx, cy);
            let pad_x = self.sim.width_pt * 0.5 + 8.0;
            let pad_y = self.sim.height_pt * 0.5 + 8.0;
            let inside = cx.abs() <= pad_x && cy.abs() <= pad_y;
            self.sim.update_pointer(inside, cx);
        }

        let want_interactive = self.sim.state.is_interactive() && (self.sim.hovered || self.sim.dragging_rail);
        let want_click_through = !want_interactive;
        if want_click_through != self.click_through {
            self.click_through = want_click_through;
            platform::set_click_through(win, want_click_through);
        }
    }
}

impl ApplicationHandler<UserEvent> for PillApp {
    fn resumed(&mut self, event_loop: &ActiveEventLoop) {
        if self.window.is_some() {
            return;
        }
        let attrs = Window::default_attributes()
            .with_title("LocalFlow Pill")
            .with_inner_size(LogicalSize::new(WINDOW_WIDTH_PT, WINDOW_HEIGHT_PT))
            .with_decorations(false)
            .with_transparent(true)
            .with_resizable(false)
            .with_active(false)
            .with_visible(false)
            .with_window_level(WindowLevel::AlwaysOnTop);

        let window = match event_loop.create_window(attrs) {
            Ok(w) => Arc::new(w),
            Err(e) => {
                eprintln!("localflow-pill: failed to create window: {e}");
                event_loop.exit();
                return;
            }
        };

        platform::configure_overlay(&window);
        platform::position_overlay(&window, self.sim.theme.position_top);

        match PillRenderer::new(window.clone()) {
            Ok(renderer) => {
                self.renderer = Some(renderer);
                self.window = Some(window);
            }
            Err(e) => {
                eprintln!("localflow-pill: failed to init wgpu renderer: {e}");
                event_loop.exit();
            }
        }
    }

    fn user_event(&mut self, event_loop: &ActiveEventLoop, _event: UserEvent) {
        self.drain_commands(event_loop);
        self.next_frame = Instant::now();
    }

    fn about_to_wait(&mut self, event_loop: &ActiveEventLoop) {
        self.drain_commands(event_loop);
        if event_loop.exiting() {
            return;
        }
        self.update_demo();

        let now = Instant::now();
        if self.sim.is_fully_hidden() {
            self.last_frame = now;
            self.sync_hover_and_visibility();
            // Sleep quietly with ~0% CPU when hidden; IPC wakes us via EventLoopProxy.
            event_loop.set_control_flow(ControlFlow::Wait);
            return;
        }

        // Strict ~60 Hz frame pacing so we never busy-spin inside `about_to_wait`.
        if now >= self.next_frame {
            let dt = now.duration_since(self.last_frame).as_secs_f32();
            self.last_frame = now;
            self.next_frame = now + Duration::from_millis(16);
            self.sim.tick(dt);
            self.sync_hover_and_visibility();
            if let Some(win) = &self.window {
                win.request_redraw();
            }
        }
        event_loop.set_control_flow(ControlFlow::WaitUntil(self.next_frame));
    }

    fn window_event(
        &mut self,
        event_loop: &ActiveEventLoop,
        _id: WindowId,
        event: WindowEvent,
    ) {
        match event {
            WindowEvent::CloseRequested => event_loop.exit(),
            WindowEvent::Resized(size) => {
                if let Some(r) = &mut self.renderer {
                    r.resize(size.width, size.height);
                }
            }
            WindowEvent::CursorMoved { position, .. } => {
                if let Some(win) = &self.window {
                    let size = win.inner_size();
                    let dpr = win.scale_factor().max(1.0) as f32;
                    let lx = (position.x as f32 - size.width as f32 * 0.5) / dpr;
                    let ly = (position.y as f32 - size.height as f32 * 0.5) / dpr;
                    self.cursor_local_pt = (lx, ly);
                    let inside = lx.abs() <= self.sim.width_pt * 0.5 + 8.0
                        && ly.abs() <= self.sim.height_pt * 0.5 + 8.0;
                    self.sim.update_pointer(inside, lx);
                    if let Some(action) = self.sim.on_pointer_drag(lx) {
                        emit_action(&action);
                    }
                }
            }
            WindowEvent::MouseInput {
                state: ElementState::Pressed,
                button: MouseButton::Left,
                ..
            } => {
                if let Some(action) = self.sim.on_pointer_down(self.cursor_local_pt.0) {
                    emit_action(&action);
                }
            }
            WindowEvent::MouseInput {
                state: ElementState::Released,
                button: MouseButton::Left,
                ..
            } => {
                self.sim.on_pointer_up();
            }
            WindowEvent::MouseWheel { delta, .. } => {
                let dy = match delta {
                    MouseScrollDelta::LineDelta(_, y) => y,
                    MouseScrollDelta::PixelDelta(p) => (p.y as f32) / 40.0,
                };
                if let Some(action) = self.sim.on_scroll(dy) {
                    emit_action(&action);
                }
            }
            WindowEvent::RedrawRequested => {
                if let (Some(win), Some(renderer)) = (&self.window, &mut self.renderer) {
                    let (w, h) = renderer.surface_size();
                    let dpr = win.scale_factor().max(1.0) as f32;
                    let uniforms = self.sim.uniforms(w, h, dpr);
                    renderer.render(&uniforms);
                }
            }
            _ => {}
        }
    }
}

fn main() {
    let args = parse_args();
    let event_loop = EventLoop::<UserEvent>::with_user_event()
        .build()
        .expect("failed to build winit event loop");

    let (tx, rx) = mpsc::channel::<PillCommand>();
    let proxy: EventLoopProxy<UserEvent> = event_loop.create_proxy();

    if !args.demo {
        let p = proxy.clone();
        spawn_stdin_reader(tx.clone(), move || {
            let _ = p.send_event(UserEvent::Wake);
        });
    }

    if let Some(port) = args.tcp_port {
        let p = proxy.clone();
        spawn_tcp_listener(port, tx, move || {
            let _ = p.send_event(UserEvent::Wake);
        });
    }

    let mut app = PillApp::new(args, rx);
    let _ = event_loop.run_app(&mut app);
    // Detached stdin/TCP reader threads can exit immediately with the main loop.
    std::process::exit(0);
}
