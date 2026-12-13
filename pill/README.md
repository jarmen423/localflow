# localflow-pill

Lightweight cross-platform GPU shader HUD for LocalFlow and Agent Voice.

- Native **WGSL** fragment shader on `wgpu` (DX12 / Vulkan / Metal) — zero WebView, zero GUI framework (~12–18 MB RAM).
- Curated 4-ribbon **Harmonic Ribbon** optics with Liquid Glass SDF shell, top-weighted specular rim, contact + ambient shadows, and sub-pixel triangular dithering.
- Hovering during TTS playback smoothly morphs the capsule into an interactive timeline scrubber (Play/Pause, click/drag seek rail, `-1s` rewind button, scroll-wheel `±1s`, and Skip) without stealing focus from your active app.
- Live-reloads custom 4-ribbon chords from `~/.localflow/pill-theme.json` (editable with `localflow-agent --color-picker`).

## Module layout

- `src/state.rs` — `PillState` enum, default 4-color chords, and `~/.localflow/pill-theme.json` loader.
- `src/protocol.rs` — NDJSON stdin/TCP commands and stdout interaction actions.
- `src/sim.rs` — Pure 120 Hz spring physics, rolling history buffer, hover timeline hit-testing (unit-tested with zero GPU).
- `src/shader.wgsl` — SDF Liquid Glass + 4-ribbon optical shader + hover scrubber UI.
- `src/renderer.rs` — Minimal `wgpu` fullscreen-triangle pipeline.
- `src/platform/` — Thin OS overlay window glue (`windows.rs`, `linux.rs`, `macos.rs`).
- `src/main.rs` — Event loop orchestration and `--demo` visual test runner.

## Quick test

```bash
cargo test
cargo build --release
./target/release/localflow-pill --demo
```
