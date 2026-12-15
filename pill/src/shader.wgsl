// LocalFlow Pill — Native WGSL Fragment Shader
//
// Renders a smoked Liquid Glass SDF capsule with:
//   - tight contact + soft tanh ambient shadows
//   - 0.5pt outer dark edge seal (crisp over bright white pages)
//   - analytical top specular glass rim + triangular dithering
//   - 4-ribbon Vivid Harmonic Ribbon optical strands with phosphor bloom
//   - smooth hover morph into an interactive TTS timeline scrubber (Play/Pause,
//     scrubbable progress rail with hover preview bead, -1s step, and Skip).

struct Varyings {
    @builtin(position) position: vec4f,
    @location(0) uv: vec2f,
}

@vertex
fn vs_main(@builtin(vertex_index) vid: u32) -> Varyings {
    var positions = array<vec2f, 3>(
        vec2f(-1.0, -1.0),
        vec2f(3.0, -1.0),
        vec2f(-1.0, 3.0),
    );
    let p = positions[vid];
    return Varyings(vec4f(p, 0.0, 1.0), vec2f(p.x * 0.5 + 0.5, 0.5 - p.y * 0.5));
}

struct PillUniforms {
    screen: vec4f,      // res_x, res_y, dpr, scale
    geom: vec4f,        // width_pt, height_pt, opacity, hover_t
    timing: vec4f,      // time_s, level, progress, motion_code
    flags: vec4f,       // is_paused, unheard_count, hover_x_pt, hover_zone
    ribbon0: vec4f,     // r, g, b, chroma
    ribbon1: vec4f,     // r, g, b, glow
    ribbon2: vec4f,     // r, g, b, ribbon_count
    ribbon3: vec4f,     // r, g, b, scrub_preview (-1 when inactive)
    hist: array<vec4f, 16>,
}

@group(0) @binding(0) var<uniform> u: PillUniforms;

// Timeline control coordinates (must match `sim.rs`)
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
    let len = length(g);
    if (len < 1e-5) {
        return vec2f(0.0, -1.0);
    }
    return g / len;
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

fn comp(dst: ptr<function, vec4f>, col: vec3f, a_in: f32) {
    let a = clamp(a_in, 0.0, 1.0);
    (*dst) = vec4f(col * a + (*dst).rgb * (1.0 - a), a + (*dst).a * (1.0 - a));
}

fn dithered(res_in: vec4f, pos: vec2f) -> vec4f {
    var res = res_in;
    if (res.a > 0.0) {
        let px = floor(pos);
        let n1 = fract(52.9829189 * fract(dot(px, vec2f(0.06711056, 0.00583715))));
        let n2 = fract(52.9829189 * fract(dot(px + vec2f(17.0, 31.0), vec2f(0.06711056, 0.00583715))));
        let d = ((n1 - n2) / 255.0) * res.a;
        res = vec4f(clamp(res.rgb + vec3f(d), vec3f(0.0), vec3f(res.a)), res.a);
    }
    return res;
}

fn hist_at(index: i32) -> f32 {
    let i = clamp(index, 0, 63);
    return u.hist[i / 4][i % 4];
}

fn sample_hist(t_in: f32) -> f32 {
    let idx = clamp(t_in, 0.0, 1.0) * 63.0;
    let i0 = i32(floor(idx));
    let i1 = min(i0 + 1, 63);
    return mix(hist_at(i0), hist_at(i1), fract(idx));
}

fn tune_chroma(col: vec3f, k: f32) -> vec3f {
    let lum = dot(col, vec3f(0.2126, 0.7152, 0.0722));
    return clamp(mix(vec3f(lum), col, k), vec3f(0.0), vec3f(1.0));
}

// Analytical slope-corrected optical ribbon with chromatic phosphor aura
fn draw_strand(
    light_acc: ptr<function, vec3f>,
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
    let halo = exp(-perp * perp / (aura_w * aura_w)) * 0.48 * glow_k * intensity;
    let wide_phosphor = exp(-perp * perp / ((aura_w * 2.1) * (aura_w * 2.1))) * 0.14 * glow_k * intensity;
    let core = cov(perp - thickness, aa) * intensity;
    let center_lift = exp(-perp * perp / max(thickness * thickness * 0.42, 0.04)) * 0.18 * intensity;
    (*light_acc) += col * (halo + wide_phosphor + core * 1.12) + vec3f(1.0) * center_lift;
}

// SDF Play triangle pointing right, centered at origin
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

// SDF Pause bars `||`, centered at origin
fn sd_pause_glyph(p: vec2f) -> f32 {
    let left_bar = rounded_box(p - vec2f(-2.1, 0.0), vec2f(1.05, 3.6), 0.7);
    let right_bar = rounded_box(p - vec2f(2.1, 0.0), vec2f(1.05, 3.6), 0.7);
    return min(left_bar, right_bar);
}

// SDF Double-left chevron `<<` for -1s rewind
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

// SDF Skip `>|`, centered at origin
fn sd_skip_glyph(p: vec2f) -> f32 {
    let tri = sd_play_glyph((p - vec2f(-1.4, 0.0)) * 1.15) / 1.15;
    let bar = rounded_box(p - vec2f(3.4, 0.0), vec2f(0.85, 3.3), 0.55);
    return min(tri, bar);
}

@fragment
fn fs_main(in: Varyings) -> @location(0) vec4f {
    let res_px = u.screen.xy;
    let dpr = max(u.screen.z, 1.0);
    let scale = max(u.screen.w, 0.01);
    let pos = in.uv * res_px;
    let pt = (pos - res_px * 0.5) / (dpr * scale);

    let px = 1.0 / (dpr * scale);
    let aa = px * 0.70;
    let edge_aa = px * 0.5;

    let width = u.geom.x;
    let height = u.geom.y;
    let opacity = u.geom.z;
    let hover_t = clamp(u.geom.w, 0.0, 1.0);
    if (opacity < 0.002) {
        return vec4f(0.0);
    }

    let hs = vec2f(width, height) * 0.5;
    let r = hs.y;
    let d = rounded_box(pt, hs, r);
    let shape = cov(d, edge_aa);

    let t = u.timing.x;
    let level = u.timing.y;
    let progress = clamp(u.timing.z, 0.0, 1.0);
    let motion = i32(round(u.timing.w));

    let is_paused = u.flags.x > 0.5;
    let unheard = i32(round(u.flags.y));
    let hover_zone = i32(round(u.flags.w));

    let chroma = u.ribbon0.w;
    let glow_k = u.ribbon1.w;
    let ribbon_count = i32(round(u.ribbon2.w));
    let scrub_preview = u.ribbon3.w;

    let c0 = tune_chroma(u.ribbon0.rgb, chroma);
    let c1 = tune_chroma(u.ribbon1.rgb, chroma);
    let c2 = tune_chroma(u.ribbon2.rgb, chroma);
    let c3 = tune_chroma(u.ribbon3.rgb, chroma);

    var res = vec4f(0.0);

    let is_booting = motion == 10;
    let is_ready = motion == 9;
    let is_vortex_state = is_booting || is_ready;
    let ready_shell = select(
        1.0,
        select(sstep(0.08, 0.36, progress), 0.18, is_booting),
        is_vortex_state,
    );
    let ready_bloom = select(
        0.0,
        sstep(0.42, 0.56, progress) * (1.0 - sstep(0.76, 0.98, progress)),
        is_ready,
    );

    // 0. Booting / Ready startup: compact pill-sized optical vortex collapsing into the capsule.
    // Both states share continuous `spin = t * 7.8` so Booting -> Ready has zero phase jump.
    var ready_swirl_inside = vec3f(0.0);
    if (is_vortex_state) {
        let swirl_env = select(
            sstep(0.0, 0.10, progress) * (1.0 - sstep(0.30, 0.56, progress)),
            1.0,
            is_booting,
        );
        if (swirl_env > 0.004) {
            let morph_x = select(sstep(0.18, 0.52, progress), 0.0, is_booting);
            let sp = vec2f(pt.x / mix(1.0, 2.2, morph_x), pt.y);
            let rad = length(sp);
            let ang = atan2(sp.y, sp.x);
            let spin = t * 7.8;

            // Keep vortex tight (~25pt diameter, matching the 26pt pill height)
            let r_peak = select(
                mix(9.8, 2.2, sstep(0.0, 0.46, progress)),
                9.8 + 0.9 * sin(t * 3.2),
                is_booting,
            );
            let r_spread = mix(4.6, 3.2, morph_x);
            let r_cap = sstep(13.2, 9.2, rad);
            let r_env = sstep(0.4, 2.6, rad) * exp(-pow((rad - r_peak) / r_spread, 2.0)) * r_cap;

            // Differential angular shear: faster whirlpool pull near the eye of the vortex
            let vortex_twist = (1.0 - 0.52 * morph_x) * (4.4 / (rad + 2.3) + rad * 0.14);

            var sw = vec3f(0.0);
            var arm_cols = array<vec3f, 4>(c0, c1, c2, c3);
            for (var k = 0; k < 4; k++) {
                let ph = ang - spin + vortex_twist + f32(k) * 1.5707963;
                let d_ang = abs(atan2(sin(ph), cos(ph)));
                let arc_d = d_ang * max(rad, 1.8);
                let strand = exp(-arc_d * arc_d / 0.85) + 0.36 * exp(-arc_d * arc_d / 4.2);
                sw += arm_cols[k] * strand * r_env;
            }
            // Tight luminous eye pinch as the vortex pulls inward before morphing into the pill
            let core_str = select(sstep(0.14, 0.42, progress), 0.38 + 0.16 * sin(t * 4.5), is_booting);
            let core_glow = exp(-rad * rad / 9.5) * core_str;
            sw += mix(c1, c0, 0.58) * core_glow * 0.92;
            sw *= swirl_env * glow_k;

            ready_swirl_inside = sw;

            // Outer vortex rim clipped tightly around the pill footprint
            let outer_mask = 1.0 - shape * ready_shell;
            let sw_map = sw / (vec3f(1.0) + sw * 0.55);
            let sw_max = max(sw_map.r, max(sw_map.g, sw_map.b));
            if (sw_max > 0.003 && outer_mask > 0.003) {
                comp(&res, sw_map / max(sw_max, 1e-4), clamp(sw_max * 0.92, 0.0, 0.92) * outer_mask);
            }
        }

        // Tight emerald phosphor aura hugging the capsule edge during the ready bloom
        if (ready_bloom > 0.004) {
            let halo_d = max(d, 0.0);
            let green_aura = exp(-halo_d * halo_d / 11.0) * 0.32 * ready_bloom * glow_k * (1.0 - shape);
            comp(&res, mix(c1, c2, 0.45), green_aura);
        }
    }

    // 1. Liquid Glass SDF Shell: tight contact shadow + soft ambient shadow
    let contact_d = rounded_box(pt - vec2f(0.0, 0.95), hs, r);
    let ambient_d = rounded_box(pt - vec2f(0.0, 2.6), hs, r);
    let thrown = (0.44 * falloff(contact_d, 1.35) + 0.17 * falloff(ambient_d, 4.4)) * ready_shell;
    comp(&res, vec3f(0.0), thrown * (1.0 - shape));

    // Smoked obsidian glass body
    let body_col = mix(
        vec3f(0.068, 0.070, 0.084),
        vec3f(0.024, 0.026, 0.033),
        clamp((pt.y + hs.y) / max(height, 1.0), 0.0, 1.0),
    );
    comp(&res, body_col, 0.965 * shape * ready_shell);

    // 0.5pt outer dark seal (razor sharp on white web pages)
    let seal = cov(abs(d - 0.25) - 0.25, edge_aa);
    comp(&res, vec3f(0.0), 0.56 * seal * ready_shell);

    // Faint Leica center-axis micro-graduation ticks (fade out when timeline opens)
    let pad = 8.5;
    let span = max(hs.x - pad, 1.0);
    let nx = pt.x / span;
    let inside_x = sstep(1.05, 0.80, abs(nx));
    let env = pow(max(0.0, 1.0 - nx * nx), 0.88);
    let ribbon_vis = 1.0 - 0.84 * hover_t;

    let tick_cell = ((pt.x + 2.0) - 4.0 * floor((pt.x + 2.0) / 4.0)) - 2.0;
    let tick_mask = cov(abs(tick_cell) - 0.24, aa) * cov(abs(pt.y) - 1.2, aa) * inside_x;
    comp(&res, vec3f(0.86, 0.90, 0.96), 0.065 * ribbon_vis * tick_mask * shape * ready_shell);

    // 2. Optical 4-Ribbon Harmonic Field
    var light_acc = vec3f(0.0);
    let max_y = hs.y - 3.3;

    // Soft multi-color chromatic phosphor bed
    let gt = clamp(length(pt * vec2f(0.68, 1.45)) / (38.0 + 16.0 * level), 0.0, 1.0);
    let bed = mix(mix(c1, c2, 0.5 + 0.5 * nx), c3, 0.35 * (1.0 - abs(nx)));
    light_acc += bed * (0.045 + 0.08 * level) * glow_k * (1.0 - gt) * (1.0 - gt) * (0.35 + 0.65 * ribbon_vis);

    if (ribbon_vis > 0.02) {
        if (motion == 4) {
            // Unheard: calm chromatic filament + 1..4 luminous queue pearls
            let pulse = 0.65 + 0.35 * sin(t * 2.1);
            let w_a = sin(nx * 3.2 - t * 1.4) * 1.3 * env;
            let w_b = -sin(nx * 2.6 + t * 1.1) * 1.1 * env;
            draw_strand(&light_acc, abs(pt.y - w_b), 0.0, 0.42, 2.0, c3, 0.55 * inside_x * ribbon_vis, glow_k, aa);
            draw_strand(&light_acc, abs(pt.y - w_a), 0.0, 0.46, 2.0, c1, 0.72 * inside_x * ribbon_vis, glow_k, aa);
            let n_pips = clamp(unheard, 1, 4);
            for (var k = 0; k < 4; k++) {
                if (k >= n_pips) { continue; }
                let px0 = (f32(k) - f32(n_pips - 1) * 0.5) * 8.5;
                let bd = length(pt - vec2f(px0, 0.0)) - (1.7 + 0.25 * pulse);
                let pc = select(c2, c1, (k % 2) == 0);
                light_acc += pc * 0.45 * pulse * exp(-max(bd, 0.0) * max(bd, 0.0) / 6.0);
                light_acc += mix(pc, c0, 0.65) * 0.95 * cov(bd, aa);
            }
        } else if (motion == 3) {
            // Paused: 4 ribbons hovering gently in suspended animation
            let br = 0.8 + 0.2 * sin(t * 1.3);
            let w0 = sin(nx * 4.2 + 0.3) * 3.2 * br * env;
            let w1 = sin(nx * 3.4 - 1.1) * 4.4 * br * env;
            let w2 = -sin(nx * 5.0 + 0.8) * 3.6 * br * env;
            let w3 = cos(nx * 2.8 + 0.2) * 2.6 * br * env;
            if (ribbon_count >= 4) { draw_strand(&light_acc, abs(pt.y - w3), 0.0, 0.48, 1.8, c3, 0.65 * inside_x * ribbon_vis, glow_k, aa); }
            if (ribbon_count >= 3) { draw_strand(&light_acc, abs(pt.y - w2), 0.0, 0.50, 1.8, c2, 0.72 * inside_x * ribbon_vis, glow_k, aa); }
            draw_strand(&light_acc, abs(pt.y - w1), 0.0, 0.52, 1.8, c1, 0.78 * inside_x * ribbon_vis, glow_k, aa);
            draw_strand(&light_acc, abs(pt.y - w0), 0.0, 0.56, 1.6, c0, 0.84 * inside_x * ribbon_vis, glow_k, aa);
        } else if (motion == 2) {
            // Refining (LLM): crisp 4-phase chromatic prism helix
            let head = fract(t * 0.55) * 2.5 - 1.25;
            let pkt = 0.32 + 0.75 * exp(-pow((nx - head) * 2.1, 2.0));
            let tt = t * 3.8;
            let w0 = sin(nx * 5.2 - tt) * 5.2 * pkt * env;
            let w1 = sin(nx * 5.2 - tt + 1.5708) * 5.2 * pkt * env;
            let w2 = sin(nx * 5.2 - tt + 3.1416) * 5.2 * pkt * env;
            let w3 = sin(nx * 5.2 - tt + 4.7124) * 5.2 * pkt * env;
            let s0 = 5.2 * cos(nx * 5.2 - tt) * 5.2 * pkt * env / span;
            let s1 = 5.2 * cos(nx * 5.2 - tt + 1.5708) * 5.2 * pkt * env / span;
            let s2 = 5.2 * cos(nx * 5.2 - tt + 3.1416) * 5.2 * pkt * env / span;
            let s3 = 5.2 * cos(nx * 5.2 - tt + 4.7124) * 5.2 * pkt * env / span;
            if (ribbon_count >= 4) { draw_strand(&light_acc, abs(pt.y - w3), s3, 0.54, 1.85, c3, 0.90 * pkt * inside_x * ribbon_vis, glow_k, aa); }
            if (ribbon_count >= 3) { draw_strand(&light_acc, abs(pt.y - w2), s2, 0.56, 1.85, c2, 0.92 * pkt * inside_x * ribbon_vis, glow_k, aa); }
            draw_strand(&light_acc, abs(pt.y - w1), s1, 0.58, 1.85, c1, 0.94 * pkt * inside_x * ribbon_vis, glow_k, aa);
            draw_strand(&light_acc, abs(pt.y - w0), s0, 0.60, 1.65, c0, 0.98 * pkt * inside_x * ribbon_vis, glow_k, aa);
        } else if (motion == 5) {
            // Transcribing (STT): taut pearl-spectrum scanning beam
            let scan = sin(t * 3.2) * 0.85;
            let beam = exp(-pow((nx - scan) * 2.6, 2.0));
            let w0 = sin(nx * 5.0 - t * 4.2) * (1.2 + 2.8 * beam) * env;
            let w1 = -sin(nx * 5.0 - t * 4.2 + 1.0) * (1.0 + 2.4 * beam) * env;
            let w2 = cos(nx * 3.8 + t * 3.0) * (0.8 + 1.8 * beam) * env;
            let w3 = -cos(nx * 4.4 - t * 2.6) * (0.6 + 1.4 * beam) * env;
            let k = (0.36 + 0.68 * beam) * inside_x * ribbon_vis;
            if (ribbon_count >= 4) { draw_strand(&light_acc, abs(pt.y - w3), 0.0, 0.44, 1.9, c3, k * 0.68, glow_k, aa); }
            if (ribbon_count >= 3) { draw_strand(&light_acc, abs(pt.y - w2), 0.0, 0.48, 1.9, c2, k * 0.80, glow_k, aa); }
            draw_strand(&light_acc, abs(pt.y - w1), 0.0, 0.54, 1.8, c1, k * 0.90, glow_k, aa);
            draw_strand(&light_acc, abs(pt.y - w0), 0.0, 0.60, 1.6, c0, k * 0.98, glow_k, aa);
        } else if (motion == 6) {
            // Done: coherent outward emerald flare
            let cyc = fract(t * 0.75);
            let ring_x = cyc * 1.35;
            let wf = exp(-pow((abs(nx) - ring_x) * 4.8, 2.0)) * (1.0 - cyc * 0.72);
            let w0 = sin(nx * 4.0) * 1.9 * wf * env;
            let w1 = -w0 * 0.75;
            draw_strand(&light_acc, abs(pt.y - w1), 0.0, 0.50, 2.4, c2, (0.30 + 0.70 * wf) * inside_x * ribbon_vis, glow_k, aa);
            draw_strand(&light_acc, abs(pt.y - w0), 0.0, 0.62, 2.1, c1, (0.38 + 0.94 * wf) * inside_x * ribbon_vis, glow_k, aa);
            draw_strand(&light_acc, abs(pt.y), 0.0, 0.46, 1.6, c0, (0.28 + 0.85 * wf) * inside_x * ribbon_vis, glow_k, aa);
        } else if (motion == 7) {
            // Error / Saved: double lateral pulse
            let beat = pow(max(0.0, sin(t * 4.8)), 4.0) + 0.6 * pow(max(0.0, sin(t * 4.8 - 0.9)), 4.0);
            let amp = (0.25 + 0.75 * clamp(beat, 0.0, 1.0)) * env;
            let w0 = sin(nx * 9.0 + t * 8.0) * 3.8 * amp;
            let w1 = -sin(nx * 7.0 - t * 6.5) * 3.0 * amp;
            let w2 = cos(nx * 5.0 + t * 5.2) * 2.2 * amp;
            draw_strand(&light_acc, abs(pt.y - w2), 0.0, 0.46, 2.2, c2, (0.36 + 0.52 * amp) * inside_x * ribbon_vis, glow_k, aa);
            draw_strand(&light_acc, abs(pt.y - w1), 0.0, 0.54, 2.1, c1, (0.48 + 0.70 * amp) * inside_x * ribbon_vis, glow_k, aa);
            draw_strand(&light_acc, abs(pt.y - w0), 0.0, 0.58, 1.8, c0, (0.40 + 0.60 * amp) * inside_x * ribbon_vis, glow_k, aa);
        } else if (motion == 8) {
            // WakeArmed: ultra-calm low breathing horizon
            let br = 0.4 + 0.6 * (0.5 + 0.5 * sin(t * 1.5));
            let w0 = sin(nx * 2.4 - t * 0.9) * 1.2 * br * env;
            let w1 = -sin(nx * 3.0 + t * 0.7) * 0.9 * br * env;
            draw_strand(&light_acc, abs(pt.y - w1), 0.0, 0.40, 2.1, c1, 0.45 * br * inside_x * ribbon_vis, glow_k, aa);
            draw_strand(&light_acc, abs(pt.y - w0), 0.0, 0.46, 1.8, c0, 0.55 * br * inside_x * ribbon_vis, glow_k, aa);
        } else if (motion == 10) {
            // Booting: compact optical vortex spinning live while the backend initializes
            light_acc += ready_swirl_inside * 0.95;
        } else if (motion == 9) {
            // Ready startup: vortex swirl unwinds into emerald green phosphor bloom
            light_acc += ready_swirl_inside * 0.85;

            let ribbon_in = sstep(0.28, 0.52, progress);
            let wave_pos = max(progress - 0.42, 0.0) * 3.1;
            let wf = exp(-pow((abs(nx) - wave_pos) * 4.0, 2.0))
                * sstep(0.40, 0.48, progress)
                * (1.0 - sstep(0.80, 0.98, progress));

            // Lush emerald phosphor flood inside the capsule when the ready chime rings
            let phosphor_col = vec3f(0.08, 0.95, 0.58);
            let bed_bloom = (0.24 * ready_bloom + 0.34 * wf) * (1.0 - 0.42 * abs(nx)) * exp(-pt.y * pt.y / 48.0);
            light_acc += phosphor_col * bed_bloom * glow_k;

            if (ribbon_in > 0.005) {
                let twist = (1.0 - sstep(0.30, 0.62, progress)) * 4.6;
                let amp_b = twist + (1.7 * ready_bloom + 1.8 * wf);
                let w3 = cos(nx * 3.4 - t * 4.4) * (amp_b * 0.62) * env;
                let w2 = sin(nx * 4.2 + t * 5.0) * (amp_b * 0.82) * env;
                let w1 = -sin(nx * 4.8 - t * 5.6) * (amp_b * 0.95) * env;
                let w0 = sin(nx * 5.6 + t * 6.2) * (amp_b * 0.58) * env;

                let boost_g = glow_k * (1.0 + 0.95 * ready_bloom + 0.65 * wf);
                let inten = ribbon_in * (0.48 + 0.68 * ready_bloom + 0.55 * wf) * inside_x;
                if (ribbon_count >= 4) {
                    draw_strand(&light_acc, abs(pt.y - w3), 0.0, 0.48, 2.2, c3, inten * 0.72, boost_g, aa);
                }
                if (ribbon_count >= 3) {
                    draw_strand(&light_acc, abs(pt.y - w2), 0.0, 0.56, 2.5, c2, inten * 0.96, boost_g, aa);
                }
                draw_strand(&light_acc, abs(pt.y - w1), 0.0, 0.64, 2.6, c1, inten * 1.12, boost_g, aa);
                draw_strand(&light_acc, abs(pt.y - w0), 0.0, 0.54, 1.8, c0, inten * 0.98, boost_g, aa);
            }
        } else {
            // Active Voice: motion 0 = TTS L->R flow, motion 1 = Mic radial center-out
            let u_x = (nx + 1.0) * 0.5;
            let amp = select(
                mix(sample_hist(u_x * 0.52), sample_hist((1.0 - u_x) * 0.52), 0.62),
                sample_hist(abs(nx) * 0.65),
                motion == 1,
            ) * env;
            let dir = select(-1.0, 1.0, motion == 1);

            let w3 = (sin(nx * 4.2 + t * 4.6 * dir + 4.4) * 0.72 + cos(nx * 7.8 - t * 3.1) * 0.28) * amp * (max_y * 0.94);
            let s3 = (4.2 * cos(nx * 4.2 + t * 4.6 * dir + 4.4) * 0.72 - 7.8 * sin(nx * 7.8 - t * 3.1) * 0.28) * amp * (max_y * 0.94) / span;

            let w2 = (sin(nx * 5.4 - t * 5.6 + 2.8) * 0.70 - cos(nx * 9.2 + t * 3.6) * 0.30) * amp * (max_y * 0.92);
            let s2 = (5.4 * cos(nx * 5.4 - t * 5.6 + 2.8) * 0.70 + 9.2 * sin(nx * 9.2 + t * 3.6) * 0.30) * amp * (max_y * 0.92) / span;

            let w1 = (cos(nx * 4.8 + t * 5.2 * dir + 1.2) * 0.74 + sin(nx * 8.6 - t * 4.0) * 0.26) * amp * (max_y * 0.96);
            let s1 = (-4.8 * sin(nx * 4.8 + t * 5.2 * dir + 1.2) * 0.74 + 8.6 * cos(nx * 8.6 - t * 4.0) * 0.26) * amp * (max_y * 0.96) / span;

            let w0 = (sin(nx * 6.2 - t * 6.0) * 0.68 + sin(nx * 10.6 + t * 4.3 * dir) * 0.32) * amp * (max_y * 0.88);
            let s0 = (6.2 * cos(nx * 6.2 - t * 6.0) * 0.68 + 10.6 * cos(nx * 10.6 + t * 4.3 * dir) * 0.32) * amp * (max_y * 0.88) / span;

            if (ribbon_count >= 4) { draw_strand(&light_acc, abs(pt.y - w3), s3, 0.54, 1.95, c3, 0.90 * inside_x * ribbon_vis, glow_k, aa); }
            if (ribbon_count >= 3) { draw_strand(&light_acc, abs(pt.y - w2), s2, 0.56, 1.90, c2, 0.94 * inside_x * ribbon_vis, glow_k, aa); }
            draw_strand(&light_acc, abs(pt.y - w1), s1, 0.58, 1.85, c1, 0.96 * inside_x * ribbon_vis, glow_k, aa);
            draw_strand(&light_acc, abs(pt.y - w0), s0, 0.60, 1.60, c0, 0.98 * inside_x * ribbon_vis, glow_k, aa);
        }

        // Whisper-thin 1px bottom playback progress hairline when unhovered during TTS / Paused
        if ((motion == 0 || motion == 3) && progress > 0.001) {
            let prog_x = mix(-hs.x + 12.0, hs.x - 12.0, progress);
            let in_prog = sstep(prog_x + 1.0, prog_x - 1.0, pt.x) * sstep(-hs.x + 11.0, -hs.x + 12.4, pt.x);
            let p_col = mix(c1, c2, clamp((pt.x + hs.x) / max(width, 1.0), 0.0, 1.0));
            light_acc += mix(p_col, c0, 0.28) * 0.62 * ribbon_vis * in_prog * cov(abs(pt.y - (hs.y - 1.35)) - 0.38, aa);
        }
    }

    // Film-style soft highlight compression for internal optical ribbon light
    let mapped = light_acc / (vec3f(1.0) + light_acc * 0.46);
    res = vec4f(clamp(res.rgb + mapped * shape, vec3f(0.0), vec3f(res.a)), res.a);

    // 3. Interactive Hover Timeline Scrubber (morphs seamlessly over the pill during TTS/Paused)
    if (hover_t > 0.01) {
        let ui_a = sstep(0.15, 0.95, hover_t) * shape;

        // Left button: Play / Pause
        let p_pause = pt - vec2f(BTN_PAUSE_X, 0.0);
        let pause_hot = select(0.0, 1.0, hover_zone == 1);
        let pause_bg = cov(length(p_pause) - 9.5, aa);
        comp(&res, vec3f(1.0), (0.06 + 0.14 * pause_hot) * pause_bg * ui_a);
        let pause_sd = select(sd_pause_glyph(p_pause), sd_play_glyph(p_pause), is_paused);
        let pause_col = mix(vec3f(0.88, 0.91, 0.96), mix(c1, vec3f(1.0), 0.45), pause_hot);
        comp(&res, pause_col, 0.95 * cov(pause_sd, aa) * ui_a);

        // Center: Precision Scrub Rail + etched ticks + gradient progress fill + playhead pearl
        let rail_len = RAIL_RIGHT_X - RAIL_LEFT_X;
        let rail_mid = (RAIL_LEFT_X + RAIL_RIGHT_X) * 0.5;
        let rail_hot = select(0.0, 1.0, hover_zone == 2);
        let rail_half_h = mix(1.35, 1.85, rail_hot);
        let rail_sd = rounded_box(pt - vec2f(rail_mid, 0.0), vec2f(rail_len * 0.5, rail_half_h), rail_half_h);
        comp(&res, vec3f(1.0), (0.14 + 0.06 * rail_hot) * cov(rail_sd, aa) * ui_a);

        // Subtle second-marker micro-notches beneath rail
        let in_rail_x = sstep(RAIL_LEFT_X - 0.5, RAIL_LEFT_X + 0.5, pt.x) * sstep(RAIL_RIGHT_X + 0.5, RAIL_RIGHT_X - 0.5, pt.x);
        let notch_cell = ((pt.x - RAIL_LEFT_X) - 6.0 * floor((pt.x - RAIL_LEFT_X) / 6.0)) - 3.0;
        let notch = cov(abs(notch_cell) - 0.25, aa) * cov(abs(pt.y - 4.8) - 0.85, aa) * in_rail_x;
        comp(&res, vec3f(0.85, 0.90, 0.96), 0.18 * notch * ui_a);

        // Filled progress segment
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
            // Soft glow around progress bar
            comp(&res, fill_col, 0.22 * exp(-max(fill_sd, 0.0) * max(fill_sd, 0.0) / 5.0) * ui_a);
            comp(&res, mix(fill_col, c0, 0.22), 0.96 * cov(fill_sd, aa) * ui_a);
        }

        // Hover preview ghost marker on rail
        if (scrub_preview >= 0.0) {
            let prev_x = mix(RAIL_LEFT_X, RAIL_RIGHT_X, scrub_preview);
            let prev_sd = rounded_box(pt - vec2f(prev_x, 0.0), vec2f(0.65, 4.2), 0.65);
            comp(&res, c0, 0.45 * cov(prev_sd, aa) * ui_a);
        }

        // Playhead pearl
        let knob_r = mix(3.1, 4.1, rail_hot);
        let knob_d = length(pt - vec2f(fill_x, 0.0)) - knob_r;
        comp(&res, c1, 0.32 * exp(-max(knob_d, 0.0) * max(knob_d, 0.0) / 7.5) * ui_a);
        comp(&res, c0, 0.98 * cov(knob_d, aa) * ui_a);

        // Right-inner button: -1s back step (`<<`)
        let p_back = pt - vec2f(BTN_BACK1S_X, 0.0);
        let back_hot = select(0.0, 1.0, hover_zone == 3);
        let back_bg = cov(length(p_back) - 8.5, aa);
        comp(&res, vec3f(1.0), (0.04 + 0.14 * back_hot) * back_bg * ui_a);
        let back_col = mix(vec3f(0.82, 0.86, 0.92), mix(c2, vec3f(1.0), 0.45), back_hot);
        comp(&res, back_col, 0.92 * cov(sd_back1s_glyph(p_back), aa) * ui_a);

        // Right-outer button: Skip (`>|`)
        let p_skip = pt - vec2f(BTN_SKIP_X, 0.0);
        let skip_hot = select(0.0, 1.0, hover_zone == 4);
        let skip_bg = cov(length(p_skip) - 8.5, aa);
        comp(&res, vec3f(1.0), (0.04 + 0.14 * skip_hot) * skip_bg * ui_a);
        let skip_col = mix(vec3f(0.82, 0.86, 0.92), mix(c1, vec3f(1.0), 0.45), skip_hot);
        comp(&res, skip_col, 0.92 * cov(sd_skip_glyph(p_skip), aa) * ui_a);
    }

    // 4. Analytical top specular glass lip rendered OVER internal content
    let n = rounded_box_normal(pt, hs, r);
    let top = clamp(-n.y, 0.0, 1.0);
    let bot = clamp(n.y, 0.0, 1.0);
    let rim_line = cov(abs(d + 0.28) - 0.28, edge_aa);
    let base_rim = mix(vec3f(0.96, 0.97, 1.0), mix(c1, c2, 0.5 + 0.5 * nx), 0.14);
    let rim_col = mix(base_rim, vec3f(0.34, 1.0, 0.72), 0.62 * ready_bloom);
    let lit = (0.045 + (0.46 + 0.30 * ready_bloom) * pow(top, 1.8) + (0.025 + 0.16 * ready_bloom) * bot) * ready_shell;
    comp(&res, rim_col, lit * rim_line);

    // Master opacity + outer 4pt window edge safety fade
    res *= opacity;
    let edge = min(min(pos.x, res_px.x - pos.x), min(pos.y, res_px.y - pos.y));
    res *= sstep(0.0, 4.0 * dpr, edge);

    return dithered(res, pos);
}
