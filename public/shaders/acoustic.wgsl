// LocalFlow Homepage — Pass 1: HDR Acoustic Ribbon Field + Liquid Glass Pill (rgba16float)
//
// Renders directly into an HDR rgba16float target so bright optical ribbon cores
// (> 1.0) bloom naturally through blur.wgsl + post.wgsl.
// Ports the exact SDF Liquid Glass Pill, 4-ribbon Harmonic Field, Boot Vortex,
// Ready emerald phosphor bloom, and interactive Hover Timeline Scrubber from pill/src/shader.wgsl.

struct AcousticParams {
  screen: vec4f,   // res_x, res_y, dpr, time_s
  pill: vec4f,     // pill_cx_px, pill_cy_px, pill_scale, pill_alpha
  geom: vec4f,     // width_pt, height_pt, hover_t, progress
  motion: vec4f,   // motion_code, level, is_paused, hover_zone
  cursor: vec4f,   // cursor_x_px, cursor_y_px, cursor_strength, scroll_progress
  ambient: vec4f,  // ambient_alpha, field_y_px, scrub_preview, boot_progress
  c0: vec4f,       // r, g, b, chroma
  c1: vec4f,       // r, g, b, glow
  c2: vec4f,       // r, g, b, _pad
  c3: vec4f,       // r, g, b, _pad
}

@group(0) @binding(0) var<uniform> u: AcousticParams;

const BTN_PAUSE_X: f32 = -80.0;
const RAIL_LEFT_X: f32 = -58.0;
const RAIL_RIGHT_X: f32 = 44.0;
const BTN_BACK1S_X: f32 = 64.0;
const BTN_SKIP_X: f32 = 84.0;

fn sstep(e0: f32, e1: f32, x: f32) -> f32 {
  let t = clamp((x - e0) / (e1 - e0), 0.0, 1.0);
  return t * t * (3.0 - 2.0 * t);
}

fn rounded_box(p: vec2f, hs: vec2f, r: f32) -> f32 {
  let q = abs(p) - hs + r;
  return length(max(q, vec2f(0.0))) + min(max(q.x, q.y), 0.0) - r;
}

fn rounded_box_normal(p: vec2f, hs: vec2f, r: f32) -> vec2f {
  let eps = 0.25;
  let dx = rounded_box(p + vec2f(eps, 0.0), hs, r) - rounded_box(p - vec2f(eps, 0.0), hs, r);
  let dy = rounded_box(p + vec2f(0.0, eps), hs, r) - rounded_box(p - vec2f(0.0, eps), hs, r);
  let g = vec2f(dx, dy);
  let l = length(g);
  if (l < 1e-5) { return vec2f(0.0, -1.0); }
  return g / l;
}

fn segment_sd(p: vec2f, a: vec2f, b: vec2f, r: f32) -> f32 {
  let pa = p - a;
  let ba = b - a;
  let h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-6), 0.0, 1.0);
  return length(pa - ba * h) - r;
}

fn falloff(d: f32, w: f32) -> f32 {
  return 0.5 - 0.5 * tanh(clamp(d / w, -8.0, 8.0));
}

fn cov(d: f32, aa: f32) -> f32 {
  return sstep(aa, -aa, d);
}

fn tune_chroma(col: vec3f, k: f32) -> vec3f {
  let lum = dot(col, vec3f(0.2126, 0.7152, 0.0722));
  return clamp(mix(vec3f(lum), col, k), vec3f(0.0), vec3f(1.2));
}

// Analytical slope-corrected optical strand (matches pill/src/shader.wgsl)
fn draw_strand(
  acc: ptr<function, vec3f>,
  y_dist: f32,
  slope: f32,
  thickness: f32,
  aura_w: f32,
  col: vec3f,
  intensity: f32,
  glow_k: f32,
  aa: f32,
) {
  let perp = y_dist / sqrt(1.0 + slope * slope);
  let halo = exp(-perp * perp / (aura_w * aura_w)) * 0.44 * glow_k * intensity;
  let wide = exp(-perp * perp / ((aura_w * 2.2) * (aura_w * 2.2))) * 0.13 * glow_k * intensity;
  let core = cov(perp - thickness, aa) * intensity;
  let hot = exp(-perp * perp / max(thickness * thickness * 0.44, 0.04)) * 0.22 * intensity;
  (*acc) += col * (halo + wide + core * 1.18) + vec3f(1.0) * hot;
}

fn sd_play_glyph(p: vec2f) -> f32 {
  let a = vec2f(-2.6, -3.5);
  let b = vec2f(3.6, 0.0);
  let c = vec2f(-2.6, 3.5);
  let e0 = b - a;
  let e1 = c - b;
  let e2 = a - c;
  let v0 = p - a;
  let v1 = p - b;
  let v2 = p - c;
  let pq0 = v0 - e0 * clamp(dot(v0, e0) / dot(e0, e0), 0.0, 1.0);
  let pq1 = v1 - e1 * clamp(dot(v1, e1) / dot(e1, e1), 0.0, 1.0);
  let pq2 = v2 - e2 * clamp(dot(v2, e2) / dot(e2, e2), 0.0, 1.0);
  let s = sign(e0.x * e2.y - e0.y * e2.x);
  let d0 = vec2f(dot(pq0, pq0), s * (v0.x * e0.y - v0.y * e0.x));
  let d1 = vec2f(dot(pq1, pq1), s * (v1.x * e1.y - v1.y * e1.x));
  let d2 = vec2f(dot(pq2, pq2), s * (v2.x * e2.y - v2.y * e2.x));
  let dm = min(min(d0, d1), d2);
  return -sqrt(dm.x) * sign(dm.y) - 0.35;
}

fn sd_pause_glyph(p: vec2f) -> f32 {
  let left_bar = rounded_box(p - vec2f(-2.1, 0.0), vec2f(1.05, 3.6), 0.7);
  let right_bar = rounded_box(p - vec2f(2.1, 0.0), vec2f(1.05, 3.6), 0.7);
  return min(left_bar, right_bar);
}

fn sd_back1s_glyph(p: vec2f) -> f32 {
  let c1 = min(
    segment_sd(p, vec2f(0.2, -2.9), vec2f(-2.7, 0.0), 0.72),
    segment_sd(p, vec2f(-2.7, 0.0), vec2f(0.2, 2.9), 0.72),
  );
  let c2 = min(
    segment_sd(p, vec2f(3.7, -2.9), vec2f(0.8, 0.0), 0.72),
    segment_sd(p, vec2f(0.8, 0.0), vec2f(3.7, 2.9), 0.72),
  );
  return min(c1, c2);
}

fn sd_skip_glyph(p: vec2f) -> f32 {
  let tri = sd_play_glyph((p - vec2f(-1.4, 0.0)) * 1.15) / 1.15;
  let bar = rounded_box(p - vec2f(3.4, 0.0), vec2f(0.85, 3.3), 0.55);
  return min(tri, bar);
}

fn synth_envelope(x: f32, t: f32) -> f32 {
  let a = 0.45 + 0.55 * sin(x * 3.1 - t * 2.4) * cos(x * 1.7 + t * 1.3);
  let b = 0.5 + 0.5 * sin(x * 5.7 + t * 3.8);
  return clamp(0.28 + 0.48 * abs(a) + 0.24 * b, 0.12, 1.0);
}

@fragment fn fs_main(@location(0) uv: vec2f) -> @location(0) vec4f {
  let res = u.screen.xy;
  let dpr = max(u.screen.z, 1.0);
  let t = u.screen.w;
  let pos = uv * res;

  let chroma = u.c0.w;
  let glow_k = u.c1.w;
  let c0 = tune_chroma(u.c0.rgb, chroma);
  let c1 = tune_chroma(u.c1.rgb, chroma);
  let c2 = tune_chroma(u.c2.rgb, chroma);
  let c3 = tune_chroma(u.c3.rgb, chroma);

  let ambient_a = clamp(u.ambient.x, 0.0, 1.0);
  let field_y = u.ambient.y;
  let scroll_p = u.cursor.w;

  // 1. Quiet obsidian darkroom floor + cursor-reactive studio dot lattice
  let floor_top = vec3f(0.032, 0.036, 0.048);
  let floor_bot = vec3f(0.022, 0.024, 0.032);
  var col = mix(floor_top, floor_bot, uv.y);

  let cur = u.cursor.xy;
  let cur_s = u.cursor.z;
  let fc = pos - cur;
  let cd = length(fc);
  let push = cur_s * exp(-(cd * cd) / pow(240.0 * dpr, 2.0) * 2.0);
  let c_dir = fc / max(cd, 1.0);

  let sp = 28.0 * dpr;
  let g = pos - c_dir * push * 9.0 * dpr;
  let gi = floor(g / sp + 0.5);
  let gc = g / sp - gi;
  let dot_r = (0.85 + 0.45 * push) * dpr;
  let dot_m = sstep(dot_r + 0.75 * dpr, max(dot_r - 0.5 * dpr, 0.0), length(gc) * sp);

  var cross_m = 0.0;
  let mx5 = gi.x - 5.0 * floor(gi.x / 5.0);
  let my5 = gi.y - 5.0 * floor(gi.y / 5.0);
  if (abs(mx5) < 0.01 && abs(my5) < 0.01) {
    let a = abs(gc) * sp;
    let h_arm = step(a.x, 0.55 * dpr) * step(a.y, 4.0 * dpr);
    let v_arm = step(a.y, 0.55 * dpr) * step(a.x, 4.0 * dpr);
    cross_m = max(h_arm, v_arm);
  }
  let lattice_col = mix(vec3f(0.45, 0.52, 0.68), c1, 0.35 + 0.55 * push);
  let lattice_fade = 0.55 + 0.45 * (1.0 - scroll_p * 0.5);
  col += lattice_col * (dot_m * mix(0.026, 0.085, push) + cross_m * 0.035) * lattice_fade;

  // 2. Wide Atmospheric 4-Ribbon Acoustic Silk Field (restrained, quiet depth)
  if (ambient_a > 0.004) {
    let fx = (pos.x - res.x * 0.5) / max(res.x * 0.5, 1.0);
    let fy = (pos.y - field_y) / (max(res.y * 0.16, 85.0 * dpr));
    let x_env = pow(max(0.0, 1.0 - fx * fx * 0.92), 1.35);

    // Subtle cursor excitation on the ribbon field
    let prox = cur_s * exp(-pow(length(pos - cur) / (280.0 * dpr), 2.0));
    let breath = (0.62 + 0.38 * sin(t * 0.85 + fx * 1.4)) * (1.0 + 0.35 * prox);
    let amp = (0.28 + 0.24 * u.motion.y) * x_env * breath;

    let phase_s = t * 0.85 + scroll_p * 2.2;
    let y3 = (sin(fx * 3.0 + phase_s * 1.05 + 4.2) * 0.72 + cos(fx * 5.8 - t * 0.62) * 0.28) * amp * 1.05;
    let y2 = (sin(fx * 3.7 - phase_s * 1.25 + 2.5) * 0.70 - cos(fx * 6.4 + t * 0.78) * 0.30) * amp * 0.96;
    let y1 = (cos(fx * 3.3 + phase_s * 1.15 + 1.0) * 0.74 + sin(fx * 6.0 - t * 0.88) * 0.26) * amp * 1.02;
    let y0 = (sin(fx * 4.2 - phase_s * 1.32) * 0.68 + sin(fx * 7.2 + t * 0.92) * 0.32) * amp * 0.84;

    var amb_acc = vec3f(0.0);
    let aa_f = 1.6 / max(res.y * 0.16, 85.0 * dpr);
    let field_i = ambient_a * (0.24 + 0.18 * prox);

    // Soft phosphor atmospheric bed
    let bed_r = length(vec2f(fx * 0.95, fy * 0.68));
    let bed_col = mix(mix(c1, c2, 0.5 + 0.5 * fx), c3, 0.32 * (1.0 - abs(fx)));
    amb_acc += bed_col * exp(-bed_r * bed_r * 2.2) * 0.14 * ambient_a;

    // 4 delicate analytical strands (clean and light, never loud)
    let w_px = 0.011;
    let aura_f = 0.14;
    let s3 = exp(-pow(abs(fy - y3) / aura_f, 2.0)) * 0.42 + sstep(w_px + aa_f, w_px - aa_f, abs(fy - y3)) * 0.85;
    let s2 = exp(-pow(abs(fy - y2) / aura_f, 2.0)) * 0.44 + sstep(w_px + aa_f, w_px - aa_f, abs(fy - y2)) * 0.92;
    let s1 = exp(-pow(abs(fy - y1) / aura_f, 2.0)) * 0.48 + sstep(w_px + aa_f, w_px - aa_f, abs(fy - y1)) * 1.02;
    let s0 = exp(-pow(abs(fy - y0) / (aura_f * 0.78), 2.0)) * 0.38 + sstep(w_px * 0.9 + aa_f, w_px * 0.9 - aa_f, abs(fy - y0)) * 0.90;

    amb_acc += c3 * s3 * field_i * 0.78;
    amb_acc += c2 * s2 * field_i * 0.88;
    amb_acc += c1 * s1 * field_i * 1.00;
    amb_acc += c0 * s0 * field_i * 0.65;

    col += amb_acc * x_env;
  }

  // 3. Real Interactive LocalFlow SDF Liquid Glass Pill (pixel-locked to Hero DOM slot)
  let pill_alpha = clamp(u.pill.w, 0.0, 1.0);
  if (pill_alpha > 0.004) {
    let pill_center = u.pill.xy;
    let pill_scale = max(u.pill.z, 0.1);
    let pt = (pos - pill_center) / (dpr * pill_scale);

    // Quick bounding cull so distant pixels skip all SDF math
    if (abs(pt.x) < 160.0 && abs(pt.y) < 64.0) {
      let px = 1.0 / (dpr * pill_scale);
      let aa = px * 0.72;
      let edge_aa = px * 0.52;

      let width = u.geom.x;
      let height = u.geom.y;
      let hover_t = clamp(u.geom.z, 0.0, 1.0);
      let progress = clamp(u.geom.w, 0.0, 1.0);

      let motion = i32(round(u.motion.x));
      let level = u.motion.y;
      let is_paused = u.motion.z > 0.5;
      let hover_zone = i32(round(u.motion.w));
      let scrub_preview = u.ambient.z;
      let boot_p = clamp(u.ambient.w, 0.0, 1.0);

      let hs = vec2f(width, height) * 0.5;
      let r = hs.y;
      let d = rounded_box(pt, hs, r);
      let shape = cov(d, edge_aa);

      let is_booting = motion == 10;
      let is_ready = motion == 9;
      let is_vortex = is_booting || is_ready;
      let ready_shell = select(
        1.0,
        select(sstep(0.08, 0.36, boot_p), 0.18, is_booting),
        is_vortex,
      );
      let ready_bloom = select(
        0.0,
        sstep(0.42, 0.56, boot_p) * (1.0 - sstep(0.78, 0.98, boot_p)),
        is_ready,
      );

      var pill_rgb = col;
      var ready_swirl = vec3f(0.0);

      // Compact pill-sized optical vortex (Booting -> Ready)
      if (is_vortex) {
        let swirl_env = select(
          sstep(0.0, 0.10, boot_p) * (1.0 - sstep(0.30, 0.56, boot_p)),
          1.0,
          is_booting,
        );
        if (swirl_env > 0.004) {
          let morph_x = select(sstep(0.18, 0.52, boot_p), 0.0, is_booting);
          let sp_v = vec2f(pt.x / mix(1.0, 2.2, morph_x), pt.y);
          let rad = length(sp_v);
          let ang = atan2(sp_v.y, sp_v.x);
          let spin = t * 7.4;

          let r_peak = select(
            mix(9.8, 2.2, sstep(0.0, 0.46, boot_p)),
            9.8 + 0.9 * sin(t * 3.2),
            is_booting,
          );
          let r_spread = mix(4.6, 3.2, morph_x);
          let r_cap = sstep(13.6, 9.2, rad);
          let r_env = sstep(0.4, 2.6, rad) * exp(-pow((rad - r_peak) / r_spread, 2.0)) * r_cap;
          let twist = (1.0 - 0.52 * morph_x) * (4.4 / (rad + 2.3) + rad * 0.14);

          var sw = vec3f(0.0);
          var arm_cols = array<vec3f, 4>(c0, c1, c2, c3);
          for (var k = 0; k < 4; k++) {
            let ph = ang - spin + twist + f32(k) * 1.5707963;
            let d_ang = abs(atan2(sin(ph), cos(ph)));
            let arc_d = d_ang * max(rad, 1.8);
            let strand = exp(-arc_d * arc_d / 0.85) + 0.36 * exp(-arc_d * arc_d / 4.2);
            sw += arm_cols[k] * strand * r_env;
          }
          let core_str = select(sstep(0.14, 0.42, boot_p), 0.40 + 0.16 * sin(t * 4.5), is_booting);
          sw += mix(c1, c0, 0.58) * exp(-rad * rad / 9.5) * core_str * 0.95;
          sw *= swirl_env * glow_k;
          ready_swirl = sw;

          let outer_mask = 1.0 - shape * ready_shell;
          pill_rgb += sw * 0.88 * outer_mask;
        }
        if (ready_bloom > 0.004) {
          let halo_d = max(d, 0.0);
          let green_aura = exp(-halo_d * halo_d / 12.0) * 0.42 * ready_bloom * glow_k * (1.0 - shape);
          pill_rgb += mix(c1, c2, 0.45) * green_aura;
        }
      }

      // Soft outer glow hugging the glass capsule
      let halo_out = max(d, 0.0);
      let aura_glow = exp(-halo_out * halo_out / 26.0) * (0.09 + 0.07 * level) * ready_shell * (1.0 - shape);
      pill_rgb += mix(c1, c2, 0.5) * aura_glow;

      // Contact & ambient shadow
      let contact_d = rounded_box(pt - vec2f(0.0, 1.1), hs, r);
      let ambient_d = rounded_box(pt - vec2f(0.0, 3.0), hs, r);
      let shadow = (0.52 * falloff(contact_d, 1.5) + 0.24 * falloff(ambient_d, 5.2)) * ready_shell * (1.0 - shape);
      pill_rgb *= (1.0 - shadow * 0.72);

      // Smoked obsidian glass body
      let body_col = mix(
        vec3f(0.068, 0.072, 0.088),
        vec3f(0.022, 0.025, 0.034),
        clamp((pt.y + hs.y) / max(height, 1.0), 0.0, 1.0),
      );
      pill_rgb = mix(pill_rgb, body_col, 0.96 * shape * ready_shell);

      // 0.5pt outer dark edge seal
      let seal = cov(abs(d - 0.25) - 0.25, edge_aa);
      pill_rgb = mix(pill_rgb, vec3f(0.0), 0.52 * seal * ready_shell);

      // Faint Leica center-axis micro-graduation ticks
      let pad = 8.5;
      let span = max(hs.x - pad, 1.0);
      let nx = pt.x / span;
      let inside_x = sstep(1.05, 0.80, abs(nx));
      let env = pow(max(0.0, 1.0 - nx * nx), 0.88);
      let ribbon_vis = 1.0 - 0.84 * hover_t;

      let tick_cell = ((pt.x + 2.0) - 4.0 * floor((pt.x + 2.0) / 4.0)) - 2.0;
      let tick_mask = cov(abs(tick_cell) - 0.24, aa) * cov(abs(pt.y) - 1.2, aa) * inside_x;
      pill_rgb = mix(pill_rgb, vec3f(0.86, 0.90, 0.96), 0.07 * ribbon_vis * tick_mask * shape * ready_shell);

      // Internal 4-ribbon optical field (HDR so bloom pass picks up bright strands)
      var light_acc = vec3f(0.0);
      let max_y = hs.y - 3.3;

      let gt = clamp(length(pt * vec2f(0.68, 1.45)) / (38.0 + 16.0 * level), 0.0, 1.0);
      let bed = mix(mix(c1, c2, 0.5 + 0.5 * nx), c3, 0.35 * (1.0 - abs(nx)));
      light_acc += bed * (0.05 + 0.085 * level) * glow_k * (1.0 - gt) * (1.0 - gt) * (0.35 + 0.65 * ribbon_vis);

      if (ribbon_vis > 0.02) {
        if (motion == 3) {
          // Paused: suspended waves
          let br = 0.82 + 0.18 * sin(t * 1.3);
          let w0 = sin(nx * 4.2 + 0.3) * 3.1 * br * env;
          let w1 = sin(nx * 3.4 - 1.1) * 4.2 * br * env;
          let w2 = -sin(nx * 5.0 + 0.8) * 3.4 * br * env;
          let w3 = cos(nx * 2.8 + 0.2) * 2.5 * br * env;
          draw_strand(&light_acc, abs(pt.y - w3), 0.0, 0.48, 1.8, c3, 0.68 * inside_x * ribbon_vis, glow_k, aa);
          draw_strand(&light_acc, abs(pt.y - w2), 0.0, 0.50, 1.8, c2, 0.74 * inside_x * ribbon_vis, glow_k, aa);
          draw_strand(&light_acc, abs(pt.y - w1), 0.0, 0.52, 1.8, c1, 0.80 * inside_x * ribbon_vis, glow_k, aa);
          draw_strand(&light_acc, abs(pt.y - w0), 0.0, 0.56, 1.6, c0, 0.86 * inside_x * ribbon_vis, glow_k, aa);
        } else if (motion == 2) {
          // Refining (LLM): crisp 4-phase chromatic prism helix
          let head = fract(t * 0.55) * 2.5 - 1.25;
          let pkt = 0.34 + 0.76 * exp(-pow((nx - head) * 2.1, 2.0));
          let tt = t * 3.8;
          let w0 = sin(nx * 5.2 - tt) * 5.2 * pkt * env;
          let w1 = sin(nx * 5.2 - tt + 1.5708) * 5.2 * pkt * env;
          let w2 = sin(nx * 5.2 - tt + 3.1416) * 5.2 * pkt * env;
          let w3 = sin(nx * 5.2 - tt + 4.7124) * 5.2 * pkt * env;
          let s0 = 5.2 * cos(nx * 5.2 - tt) * 5.2 * pkt * env / span;
          let s1 = 5.2 * cos(nx * 5.2 - tt + 1.5708) * 5.2 * pkt * env / span;
          let s2 = 5.2 * cos(nx * 5.2 - tt + 3.1416) * 5.2 * pkt * env / span;
          let s3 = 5.2 * cos(nx * 5.2 - tt + 4.7124) * 5.2 * pkt * env / span;
          draw_strand(&light_acc, abs(pt.y - w3), s3, 0.54, 1.85, c3, 0.92 * pkt * inside_x * ribbon_vis, glow_k, aa);
          draw_strand(&light_acc, abs(pt.y - w2), s2, 0.56, 1.85, c2, 0.96 * pkt * inside_x * ribbon_vis, glow_k, aa);
          draw_strand(&light_acc, abs(pt.y - w1), s1, 0.58, 1.85, c1, 0.98 * pkt * inside_x * ribbon_vis, glow_k, aa);
          draw_strand(&light_acc, abs(pt.y - w0), s0, 0.60, 1.65, c0, 1.02 * pkt * inside_x * ribbon_vis, glow_k, aa);
        } else if (motion == 10) {
          // Booting vortex
          light_acc += ready_swirl * 1.05;
        } else if (motion == 9) {
          // Ready: emerald phosphor bloom
          light_acc += ready_swirl * 0.85;
          let ribbon_in = sstep(0.28, 0.52, boot_p);
          let wave_pos = max(boot_p - 0.42, 0.0) * 3.1;
          let wf = exp(-pow((abs(nx) - wave_pos) * 4.0, 2.0))
            * sstep(0.40, 0.48, boot_p)
            * (1.0 - sstep(0.80, 0.98, boot_p));
          let phosphor_col = vec3f(0.08, 0.98, 0.60);
          let bed_bloom = (0.28 * ready_bloom + 0.38 * wf) * (1.0 - 0.42 * abs(nx)) * exp(-pt.y * pt.y / 48.0);
          light_acc += phosphor_col * bed_bloom * glow_k;
          if (ribbon_in > 0.005) {
            let twist = (1.0 - sstep(0.30, 0.62, boot_p)) * 4.6;
            let amp_b = twist + (1.7 * ready_bloom + 1.8 * wf);
            let w3 = cos(nx * 3.4 - t * 4.4) * (amp_b * 0.62) * env;
            let w2 = sin(nx * 4.2 + t * 5.0) * (amp_b * 0.82) * env;
            let w1 = -sin(nx * 4.8 - t * 5.6) * (amp_b * 0.95) * env;
            let w0 = sin(nx * 5.6 + t * 6.2) * (amp_b * 0.58) * env;
            let boost_g = glow_k * (1.0 + 0.95 * ready_bloom + 0.65 * wf);
            let inten = ribbon_in * (0.50 + 0.72 * ready_bloom + 0.58 * wf) * inside_x;
            draw_strand(&light_acc, abs(pt.y - w3), 0.0, 0.48, 2.2, c3, inten * 0.75, boost_g, aa);
            draw_strand(&light_acc, abs(pt.y - w2), 0.0, 0.56, 2.5, c2, inten * 0.98, boost_g, aa);
            draw_strand(&light_acc, abs(pt.y - w1), 0.0, 0.64, 2.6, c1, inten * 1.15, boost_g, aa);
            draw_strand(&light_acc, abs(pt.y - w0), 0.0, 0.54, 1.8, c0, inten * 1.02, boost_g, aa);
          }
        } else {
          // Active voice: motion 0 = TTS L->R flow, motion 1 = Mic radial center-out
          let amp_raw = select(
            synth_envelope(nx * 0.9, t),
            synth_envelope(abs(nx) * 1.2, t * 1.15),
            motion == 1,
          );
          let amp = amp_raw * (0.45 + 0.55 * level) * env;
          let dir = select(-1.0, 1.0, motion == 1);

          let w3 = (sin(nx * 4.2 + t * 4.6 * dir + 4.4) * 0.72 + cos(nx * 7.8 - t * 3.1) * 0.28) * amp * (max_y * 0.94);
          let s3 = (4.2 * cos(nx * 4.2 + t * 4.6 * dir + 4.4) * 0.72 - 7.8 * sin(nx * 7.8 - t * 3.1) * 0.28) * amp * (max_y * 0.94) / span;

          let w2 = (sin(nx * 5.4 - t * 5.6 + 2.8) * 0.70 - cos(nx * 9.2 + t * 3.6) * 0.30) * amp * (max_y * 0.92);
          let s2 = (5.4 * cos(nx * 5.4 - t * 5.6 + 2.8) * 0.70 + 9.2 * sin(nx * 9.2 + t * 3.6) * 0.30) * amp * (max_y * 0.92) / span;

          let w1 = (cos(nx * 4.8 + t * 5.2 * dir + 1.2) * 0.74 + sin(nx * 8.6 - t * 4.0) * 0.26) * amp * (max_y * 0.96);
          let s1 = (-4.8 * sin(nx * 4.8 + t * 5.2 * dir + 1.2) * 0.74 + 8.6 * cos(nx * 8.6 - t * 4.0) * 0.26) * amp * (max_y * 0.96) / span;

          let w0 = (sin(nx * 6.2 - t * 6.0) * 0.68 + sin(nx * 10.6 + t * 4.3 * dir) * 0.32) * amp * (max_y * 0.88);
          let s0 = (6.2 * cos(nx * 6.2 - t * 6.0) * 0.68 + 10.6 * cos(nx * 10.6 + t * 4.3 * dir) * 0.32) * amp * (max_y * 0.88) / span;

          draw_strand(&light_acc, abs(pt.y - w3), s3, 0.54, 1.95, c3, 0.92 * inside_x * ribbon_vis, glow_k, aa);
          draw_strand(&light_acc, abs(pt.y - w2), s2, 0.56, 1.90, c2, 0.96 * inside_x * ribbon_vis, glow_k, aa);
          draw_strand(&light_acc, abs(pt.y - w1), s1, 0.58, 1.85, c1, 1.00 * inside_x * ribbon_vis, glow_k, aa);
          draw_strand(&light_acc, abs(pt.y - w0), s0, 0.60, 1.60, c0, 1.04 * inside_x * ribbon_vis, glow_k, aa);
        }

        // Whisper-thin 1px bottom playback progress hairline when unhovered during TTS / Paused
        if ((motion == 0 || motion == 3) && progress > 0.001) {
          let prog_x = mix(-hs.x + 12.0, hs.x - 12.0, progress);
          let in_prog = sstep(prog_x + 1.0, prog_x - 1.0, pt.x) * sstep(-hs.x + 11.0, -hs.x + 12.4, pt.x);
          let p_col = mix(c1, c2, clamp((pt.x + hs.x) / max(width, 1.0), 0.0, 1.0));
          light_acc += mix(p_col, c0, 0.28) * 0.68 * ribbon_vis * in_prog * cov(abs(pt.y - (hs.y - 1.35)) - 0.38, aa);
        }
      }

      // Allow slight HDR overshoot (> 1.0) inside the pill so blur.wgsl gives true optical halation
      let mapped = light_acc / (vec3f(1.0) + light_acc * 0.34);
      pill_rgb += mapped * shape;

      // Interactive Hover Timeline Scrubber (morphs seamlessly inside the SDF capsule)
      if (hover_t > 0.01) {
        let ui_a = sstep(0.15, 0.95, hover_t) * shape;

        let p_pause = pt - vec2f(BTN_PAUSE_X, 0.0);
        let pause_hot = select(0.0, 1.0, hover_zone == 1);
        let pause_bg = cov(length(p_pause) - 9.5, aa);
        pill_rgb = mix(pill_rgb, vec3f(1.0), (0.07 + 0.15 * pause_hot) * pause_bg * ui_a);
        let pause_sd = select(sd_pause_glyph(p_pause), sd_play_glyph(p_pause), is_paused);
        let pause_col = mix(vec3f(0.90, 0.93, 0.98), mix(c1, vec3f(1.0), 0.45), pause_hot);
        pill_rgb = mix(pill_rgb, pause_col, 0.96 * cov(pause_sd, aa) * ui_a);

        let rail_len = RAIL_RIGHT_X - RAIL_LEFT_X;
        let rail_mid = (RAIL_LEFT_X + RAIL_RIGHT_X) * 0.5;
        let rail_hot = select(0.0, 1.0, hover_zone == 2);
        let rail_half_h = mix(1.35, 1.85, rail_hot);
        let rail_sd = rounded_box(pt - vec2f(rail_mid, 0.0), vec2f(rail_len * 0.5, rail_half_h), rail_half_h);
        pill_rgb = mix(pill_rgb, vec3f(1.0), (0.14 + 0.07 * rail_hot) * cov(rail_sd, aa) * ui_a);

        let in_rail_x = sstep(RAIL_LEFT_X - 0.5, RAIL_LEFT_X + 0.5, pt.x) * sstep(RAIL_RIGHT_X + 0.5, RAIL_RIGHT_X - 0.5, pt.x);
        let notch_cell = ((pt.x - RAIL_LEFT_X) - 6.0 * floor((pt.x - RAIL_LEFT_X) / 6.0)) - 3.0;
        let notch = cov(abs(notch_cell) - 0.25, aa) * cov(abs(pt.y - 4.8) - 0.85, aa) * in_rail_x;
        pill_rgb = mix(pill_rgb, vec3f(0.85, 0.90, 0.96), 0.18 * notch * ui_a);

        let fill_x = mix(RAIL_LEFT_X, RAIL_RIGHT_X, progress);
        let fill_w = max(fill_x - RAIL_LEFT_X, 0.0);
        if (fill_w > 0.2) {
          let fill_sd = rounded_box(
            pt - vec2f(RAIL_LEFT_X + fill_w * 0.5, 0.0),
            vec2f(fill_w * 0.5, rail_half_h),
            rail_half_h,
          );
          let rail_u = clamp((pt.x - RAIL_LEFT_X) / max(rail_len, 1.0), 0.0, 1.0);
          let fill_col = mix(c1, c2, rail_u);
          pill_rgb += fill_col * 0.24 * exp(-max(fill_sd, 0.0) * max(fill_sd, 0.0) / 5.0) * ui_a;
          pill_rgb = mix(pill_rgb, mix(fill_col, c0, 0.22), 0.96 * cov(fill_sd, aa) * ui_a);
        }

        if (scrub_preview >= 0.0) {
          let prev_x = mix(RAIL_LEFT_X, RAIL_RIGHT_X, scrub_preview);
          let prev_sd = rounded_box(pt - vec2f(prev_x, 0.0), vec2f(0.65, 4.2), 0.65);
          pill_rgb = mix(pill_rgb, c0, 0.50 * cov(prev_sd, aa) * ui_a);
        }

        let knob_r = mix(3.1, 4.1, rail_hot);
        let knob_d = length(pt - vec2f(fill_x, 0.0)) - knob_r;
        pill_rgb += c1 * 0.36 * exp(-max(knob_d, 0.0) * max(knob_d, 0.0) / 7.5) * ui_a;
        pill_rgb = mix(pill_rgb, c0, 0.98 * cov(knob_d, aa) * ui_a);

        let p_back = pt - vec2f(BTN_BACK1S_X, 0.0);
        let back_hot = select(0.0, 1.0, hover_zone == 3);
        let back_bg = cov(length(p_back) - 8.5, aa);
        pill_rgb = mix(pill_rgb, vec3f(1.0), (0.05 + 0.14 * back_hot) * back_bg * ui_a);
        let back_col = mix(vec3f(0.84, 0.88, 0.94), mix(c2, vec3f(1.0), 0.45), back_hot);
        pill_rgb = mix(pill_rgb, back_col, 0.94 * cov(sd_back1s_glyph(p_back), aa) * ui_a);

        let p_skip = pt - vec2f(BTN_SKIP_X, 0.0);
        let skip_hot = select(0.0, 1.0, hover_zone == 4);
        let skip_bg = cov(length(p_skip) - 8.5, aa);
        pill_rgb = mix(pill_rgb, vec3f(1.0), (0.05 + 0.14 * skip_hot) * skip_bg * ui_a);
        let skip_col = mix(vec3f(0.84, 0.88, 0.94), mix(c1, vec3f(1.0), 0.45), skip_hot);
        pill_rgb = mix(pill_rgb, skip_col, 0.94 * cov(sd_skip_glyph(p_skip), aa) * ui_a);
      }

      // Analytical top specular glass rim rendered over internal light
      let n = rounded_box_normal(pt, hs, r);
      let top = clamp(-n.y, 0.0, 1.0);
      let bot = clamp(n.y, 0.0, 1.0);
      let rim_line = cov(abs(d + 0.28) - 0.28, edge_aa);
      let base_rim = mix(vec3f(0.96, 0.98, 1.0), mix(c1, c2, 0.5 + 0.5 * nx), 0.18);
      let rim_col = mix(base_rim, vec3f(0.34, 1.0, 0.72), 0.62 * ready_bloom);
      let lit = (0.06 + (0.50 + 0.30 * ready_bloom) * pow(top, 1.8) + (0.03 + 0.16 * ready_bloom) * bot) * ready_shell;
      pill_rgb = mix(pill_rgb, rim_col, clamp(lit * rim_line, 0.0, 1.0));

      col = mix(col, pill_rgb, pill_alpha);
    }
  }

  return vec4f(col, 1.0);
}
