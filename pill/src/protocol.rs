//! Newline-delimited JSON protocol for driving `localflow-pill`.
//!
//! Commands arrive on stdin (or optional localhost TCP listener for live theme
//! preview from `--color-picker`). User interactions on the hovered pill
//! (pause, seek, scrub, skip) are written as single-line JSON events to stdout.

use crate::state::{PillState, PillThemeFile};
use serde::{Deserialize, Serialize};
use std::io::{self, BufRead, Write};
use std::net::TcpListener;
use std::sync::mpsc::Sender;
use std::thread;

/// Inbound control message sent by LocalFlow (Python) or agent-voice (Node).
#[derive(Debug, Clone, Deserialize)]
#[serde(tag = "cmd", rename_all = "snake_case")]
pub enum PillCommand {
    /// Set active state and optional live metrics.
    State {
        state: PillState,
        #[serde(default)]
        level: Option<f32>,
        #[serde(default)]
        progress: Option<f32>,
        #[serde(default)]
        unheard: Option<u32>,
        #[serde(default)]
        duration_ms: Option<u64>,
    },
    /// High-frequency audio amplitude update (`0.0..=1.0`) without changing state.
    Level {
        level: f32,
        #[serde(default)]
        progress: Option<f32>,
    },
    /// Reload `~/.localflow/pill-theme.json` from disk.
    ReloadTheme,
    /// Live-preview an unsaved theme sent by `--color-picker`.
    PreviewTheme { theme: PillThemeFile },
    /// Gracefully shut down the pill process.
    Quit,
}

/// Outbound interaction event emitted when the user interacts with the hovered pill.
#[derive(Debug, Clone, Serialize)]
#[serde(tag = "action", rename_all = "snake_case")]
pub enum PillAction {
    TogglePause,
    SeekRel { seconds: f32 },
    SeekPct { value: f32 },
    Skip,
    PlayUnheard,
}

/// Emit a single NDJSON action event to stdout for the host agent to act on.
pub fn emit_action(action: &PillAction) {
    if let Ok(line) = serde_json::to_string(action) {
        let mut out = io::stdout().lock();
        let _ = writeln!(out, "{line}");
        let _ = out.flush();
    }
}

/// Spawn background thread reading NDJSON commands from stdin.
pub fn spawn_stdin_reader(tx: Sender<PillCommand>, wake: impl Fn() + Send + 'static) {
    thread::Builder::new()
        .name("pill-stdin-ipc".into())
        .spawn(move || {
            let stdin = io::stdin();
            for line in stdin.lock().lines() {
                let Ok(line) = line else { break };
                let trimmed = line.trim();
                if trimmed.is_empty() {
                    continue;
                }
                if let Ok(cmd) = serde_json::from_str::<PillCommand>(trimmed) {
                    let quit = matches!(cmd, PillCommand::Quit);
                    if tx.send(cmd).is_err() {
                        break;
                    }
                    wake();
                    if quit {
                        break;
                    }
                }
            }
            // If parent closes stdin, exit cleanly so no orphan pill remains.
            let _ = tx.send(PillCommand::Quit);
            wake();
        })
        .ok();
}

/// Spawn optional localhost TCP control server (`127.0.0.1:<port>`) so external
/// tools like `--color-picker` can live-reload or preview themes on the running pill.
pub fn spawn_tcp_listener(
    port: u16,
    tx: Sender<PillCommand>,
    wake: impl Fn() + Send + Sync + 'static,
) {
    let Ok(listener) = TcpListener::bind(("127.0.0.1", port)) else {
        return;
    };
    let wake = std::sync::Arc::new(wake);
    thread::Builder::new()
        .name("pill-tcp-ipc".into())
        .spawn(move || {
            for stream in listener.incoming().flatten() {
                let tx = tx.clone();
                let wake = wake.clone();
                thread::spawn(move || {
                    let reader = io::BufReader::new(stream);
                    for line in reader.lines().flatten() {
                        let trimmed = line.trim();
                        if trimmed.is_empty() {
                            continue;
                        }
                        if let Ok(cmd) = serde_json::from_str::<PillCommand>(trimmed) {
                            let _ = tx.send(cmd);
                            wake();
                        }
                    }
                });
            }
        })
        .ok();
}
