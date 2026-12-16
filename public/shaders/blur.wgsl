// LocalFlow Homepage — Pass 2 & 3: Separable 9-tap Gaussian bloom at quarter resolution.
// Threshold > 0 on the horizontal pass isolates bright optical ribbon cores (> threshold)
// so only luminous strands scatter soft phosphor bloom.

struct BlurParams {
  dir: vec2f,       // (1, 0) horizontal or (0, 1) vertical
  texel: vec2f,     // 1 / src_size
  threshold: f32,   // >= 0 extracts highlights above threshold; < 0 blurs all
  spread: f32,      // tap spacing in texels
  _pad0: f32,
  _pad1: f32,
}

@group(0) @binding(0) var<uniform> params: BlurParams;
@group(0) @binding(1) var src: texture_2d<f32>;
@group(0) @binding(2) var samp: sampler;

fn tap(uv: vec2f) -> vec3f {
  let c = textureSampleLevel(src, samp, uv, 0.0).rgb;
  if (params.threshold < 0.0) { return c; }
  return max(c - vec3f(params.threshold), vec3f(0.0));
}

@fragment fn fs_main(@location(0) uv: vec2f) -> @location(0) vec4f {
  let off = params.dir * params.texel * params.spread;
  var c = tap(uv) * 0.227027;
  c = c + (tap(uv + off * 1.0) + tap(uv - off * 1.0)) * 0.1945946;
  c = c + (tap(uv + off * 2.0) + tap(uv - off * 2.0)) * 0.1216216;
  c = c + (tap(uv + off * 3.0) + tap(uv - off * 3.0)) * 0.054054;
  c = c + (tap(uv + off * 4.0) + tap(uv - off * 4.0)) * 0.016216;
  return vec4f(c, 1.0);
}
