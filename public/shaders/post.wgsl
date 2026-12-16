// LocalFlow Homepage — Pass 4: Filmic Post Composite
// Combines HDR scene + quarter-res optical phosphor bloom, soft darkroom vignette,
// smooth highlight shoulder compression, and subtle 12fps photographic micro-grain.

struct PostParams {
  res: vec2f,
  time: f32,
  halation: f32,
  grain: f32,
  vignette: f32,
  _pad0: f32,
  _pad1: f32,
}

@group(0) @binding(0) var<uniform> params: PostParams;
@group(0) @binding(1) var src: texture_2d<f32>;
@group(0) @binding(2) var halo: texture_2d<f32>;
@group(0) @binding(3) var samp: sampler;

fn hash21(p: vec2f) -> f32 {
  var q = fract(vec3f(p.x, p.y, p.x) * 0.1031);
  q = q + dot(q, q.yzx + 33.33);
  return fract((q.x + q.y) * q.z);
}

@fragment fn fs_main(@location(0) uv: vec2f) -> @location(0) vec4f {
  var c = textureSampleLevel(src, samp, uv, 0.0).rgb;
  let glow = textureSampleLevel(halo, samp, uv, 0.0).rgb;

  // Preserve chromatic phosphor bloom cleanly without muddying dark obsidian blacks
  c = c + glow * params.halation;

  // Gentle radial darkroom vignette
  let d = (uv - 0.5) * vec2f(params.res.x / max(params.res.y, 1.0), 1.0);
  c = c * (1.0 - params.vignette * smoothstep(0.32, 1.25, length(d)));

  // Smooth filmic shoulder: preserves 0..1 crispness while pulling HDR cores in gently
  let x = max(c, vec3f(0.0));
  c = x * (1.0 + x * 0.08) / (1.0 + x * 0.30) * 1.2037;

  // 12fps micro-grain eliminates 8-bit dark gradient banding
  let tick = floor(params.time * 12.0);
  let n = hash21(uv * params.res + vec2f(tick * 37.0, tick * 91.0)) - 0.5;
  c = c + n * params.grain * (1.0 - 0.55 * dot(c, vec3f(0.333)));

  return vec4f(clamp(c, vec3f(0.0), vec3f(1.0)), 1.0);
}
