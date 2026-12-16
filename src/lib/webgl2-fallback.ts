/**
 * LocalFlow Homepage — WebGL2 (GLSL ES 3.00) Parity Fallback
 *
 * Activates automatically only when a browser lacks WebGPU (`navigator.gpu`).
 * Renders the same obsidian studio lattice, 4-ribbon optical field, interactive
 * Liquid Glass SDF Pill, Boot Vortex, Hover Timeline Scrubber, filmic shoulder,
 * and 12fps micro-grain in a single fullscreen-triangle WebGL2 pass.
 */

import type { StageFrameState, StageRenderer } from "./pill-chords";

const MAX_PIXELS = 3.2e6;

const VERT_GLSL = `#version 300 es
void main() {
  vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
`;

const FRAG_GLSL = `#version 300 es
precision highp float;

uniform vec4 uScreen;   // res_x, res_y, dpr, time
uniform vec4 uPill;     // cx, cy, scale, alpha
uniform vec4 uGeom;     // width_pt, height_pt, hover_t, progress
uniform vec4 uMotion;   // motion_code, level, is_paused, hover_zone
uniform vec4 uCursor;   // cx, cy, strength, scroll_progress
uniform vec4 uAmbient;  // ambient_alpha, field_y, scrub_preview, boot_progress
uniform vec4 uC0;       // r, g, b, chroma
uniform vec4 uC1;       // r, g, b, glow
uniform vec4 uC2;       // r, g, b, halation
uniform vec4 uC3;       // r, g, b, grain

out vec4 outColor;

const float BTN_PAUSE_X = -80.0;
const float RAIL_LEFT_X = -58.0;
const float RAIL_RIGHT_X = 44.0;
const float BTN_BACK1S_X = 64.0;
const float BTN_SKIP_X = 84.0;

float sstep(float e0, float e1, float x) {
  float t = clamp((x - e0) / (e1 - e0), 0.0, 1.0);
  return t * t * (3.0 - 2.0 * t);
}

float roundedBox(vec2 p, vec2 hs, float r) {
  vec2 q = abs(p) - hs + r;
  return length(max(q, vec2(0.0))) + min(max(q.x, q.y), 0.0) - r;
}

vec2 roundedBoxNormal(vec2 p, vec2 hs, float r) {
  float eps = 0.25;
  float dx = roundedBox(p + vec2(eps, 0.0), hs, r) - roundedBox(p - vec2(eps, 0.0), hs, r);
  float dy = roundedBox(p + vec2(0.0, eps), hs, r) - roundedBox(p - vec2(0.0, eps), hs, r);
  vec2 g = vec2(dx, dy);
  float l = length(g);
  return l < 1e-5 ? vec2(0.0, -1.0) : g / l;
}

float segmentSd(vec2 p, vec2 a, vec2 b, float r) {
  vec2 pa = p - a;
  vec2 ba = b - a;
  float h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-6), 0.0, 1.0);
  return length(pa - ba * h) - r;
}

float falloff(float d, float w) { return 0.5 - 0.5 * tanh(clamp(d / w, -8.0, 8.0)); }
float cov(float d, float aa) { return sstep(aa, -aa, d); }

vec3 tuneChroma(vec3 col, float k) {
  float lum = dot(col, vec3(0.2126, 0.7152, 0.0722));
  return clamp(mix(vec3(lum), col, k), vec3(0.0), vec3(1.2));
}

void drawStrand(inout vec3 acc, float yDist, float slope, float thickness, float auraW, vec3 col, float intensity, float glowK, float aa) {
  float perp = yDist / sqrt(1.0 + slope * slope);
  float halo = exp(-perp * perp / (auraW * auraW)) * 0.48 * glowK * intensity;
  float wide = exp(-perp * perp / ((auraW * 2.3) * (auraW * 2.3))) * 0.16 * glowK * intensity;
  float core = cov(perp - thickness, aa) * intensity;
  float hot = exp(-perp * perp / max(thickness * thickness * 0.44, 0.04)) * 0.20 * intensity;
  acc += col * (halo + wide + core * 1.15) + vec3(1.0) * hot;
}

float sdPlayGlyph(vec2 p) {
  vec2 a = vec2(-2.6, -3.5), b = vec2(3.6, 0.0), c = vec2(-2.6, 3.5);
  vec2 e0 = b - a, e1 = c - b, e2 = a - c;
  vec2 v0 = p - a, v1 = p - b, v2 = p - c;
  vec2 pq0 = v0 - e0 * clamp(dot(v0, e0) / dot(e0, e0), 0.0, 1.0);
  vec2 pq1 = v1 - e1 * clamp(dot(v1, e1) / dot(e1, e1), 0.0, 1.0);
  vec2 pq2 = v2 - e2 * clamp(dot(v2, e2) / dot(e2, e2), 0.0, 1.0);
  float s = sign(e0.x * e2.y - e0.y * e2.x);
  vec2 d0 = vec2(dot(pq0, pq0), s * (v0.x * e0.y - v0.y * e0.x));
  vec2 d1 = vec2(dot(pq1, pq1), s * (v1.x * e1.y - v1.y * e1.x));
  vec2 d2 = vec2(dot(pq2, pq2), s * (v2.x * e2.y - v2.y * e2.x));
  vec2 dm = min(min(d0, d1), d2);
  return -sqrt(dm.x) * sign(dm.y) - 0.35;
}

float sdPauseGlyph(vec2 p) {
  return min(
    roundedBox(p - vec2(-2.1, 0.0), vec2(1.05, 3.6), 0.7),
    roundedBox(p - vec2(2.1, 0.0), vec2(1.05, 3.6), 0.7)
  );
}

float sdBack1sGlyph(vec2 p) {
  float c1 = min(segmentSd(p, vec2(0.2, -2.9), vec2(-2.7, 0.0), 0.72), segmentSd(p, vec2(-2.7, 0.0), vec2(0.2, 2.9), 0.72));
  float c2 = min(segmentSd(p, vec2(3.7, -2.9), vec2(0.8, 0.0), 0.72), segmentSd(p, vec2(0.8, 0.0), vec2(3.7, 2.9), 0.72));
  return min(c1, c2);
}

float sdSkipGlyph(vec2 p) {
  float tri = sdPlayGlyph((p - vec2(-1.4, 0.0)) * 1.15) / 1.15;
  float bar = roundedBox(p - vec2(3.4, 0.0), vec2(0.85, 3.3), 0.55);
  return min(tri, bar);
}

float synthEnv(float x, float t) {
  float a = 0.45 + 0.55 * sin(x * 3.1 - t * 2.4) * cos(x * 1.7 + t * 1.3);
  float b = 0.5 + 0.5 * sin(x * 5.7 + t * 3.8);
  return clamp(0.28 + 0.48 * abs(a) + 0.24 * b, 0.12, 1.0);
}

float hash21(vec2 p) {
  vec3 q = fract(vec3(p.x, p.y, p.x) * 0.1031);
  q += dot(q, q.yzx + 33.33);
  return fract((q.x + q.y) * q.z);
}

void main() {
  vec2 res = uScreen.xy;
  float dpr = max(uScreen.z, 1.0);
  float t = uScreen.w;
  // Convert gl_FragCoord (bottom-left) to top-left DOM pixel coordinates
  vec2 pos = vec2(gl_FragCoord.x, res.y - gl_FragCoord.y);
  vec2 uv = pos / max(res, vec2(1.0));

  float chroma = uC0.w;
  float glowK = uC1.w;
  vec3 c0 = tuneChroma(uC0.rgb, chroma);
  vec3 c1 = tuneChroma(uC1.rgb, chroma);
  vec3 c2 = tuneChroma(uC2.rgb, chroma);
  vec3 c3 = tuneChroma(uC3.rgb, chroma);

  float ambientA = clamp(uAmbient.x, 0.0, 1.0);
  float fieldY = uAmbient.y;
  float scrollP = uCursor.w;

  vec3 col = mix(vec3(0.032, 0.036, 0.048), vec3(0.022, 0.024, 0.032), uv.y);

  // Studio dot lattice
  vec2 cur = uCursor.xy;
  float curS = uCursor.z;
  vec2 fc = pos - cur;
  float cd = length(fc);
  float push = curS * exp(-(cd * cd) / pow(240.0 * dpr, 2.0) * 2.0);
  vec2 cDir = fc / max(cd, 1.0);
  float sp = 28.0 * dpr;
  vec2 g = pos - cDir * push * 9.0 * dpr;
  vec2 gi = floor(g / sp + 0.5);
  vec2 gc = g / sp - gi;
  float dotR = (0.85 + 0.45 * push) * dpr;
  float dotM = sstep(dotR + 0.75 * dpr, max(dotR - 0.5 * dpr, 0.0), length(gc) * sp);
  float crossM = 0.0;
  if (abs(mod(gi.x, 5.0)) < 0.01 && abs(mod(gi.y, 5.0)) < 0.01) {
    vec2 a = abs(gc) * sp;
    crossM = max(step(a.x, 0.55 * dpr) * step(a.y, 4.0 * dpr), step(a.y, 0.55 * dpr) * step(a.x, 4.0 * dpr));
  }
  vec3 latCol = mix(vec3(0.45, 0.52, 0.68), c1, 0.35 + 0.55 * push);
  col += latCol * (dotM * mix(0.026, 0.085, push) + crossM * 0.035) * (0.55 + 0.45 * (1.0 - scrollP * 0.5));

  // Wide atmospheric 4-ribbon wave field
  if (ambientA > 0.004) {
    float fx = (pos.x - res.x * 0.5) / max(res.x * 0.5, 1.0);
    float fy = (pos.y - fieldY) / max(res.y * 0.16, 85.0 * dpr);
    float xEnv = pow(max(0.0, 1.0 - fx * fx * 0.92), 1.35);
    float prox = curS * exp(-pow(length(pos - cur) / (280.0 * dpr), 2.0));
    float breath = (0.62 + 0.38 * sin(t * 0.85 + fx * 1.4)) * (1.0 + 0.35 * prox);
    float amp = (0.28 + 0.24 * uMotion.y) * xEnv * breath;
    float phaseS = t * 0.85 + scrollP * 2.2;

    float y3 = (sin(fx * 3.0 + phaseS * 1.05 + 4.2) * 0.72 + cos(fx * 5.8 - t * 0.62) * 0.28) * amp * 1.05;
    float y2 = (sin(fx * 3.7 - phaseS * 1.25 + 2.5) * 0.70 - cos(fx * 6.4 + t * 0.78) * 0.30) * amp * 0.96;
    float y1 = (cos(fx * 3.3 + phaseS * 1.15 + 1.0) * 0.74 + sin(fx * 6.0 - t * 0.88) * 0.26) * amp * 1.02;
    float y0 = (sin(fx * 4.2 - phaseS * 1.32) * 0.68 + sin(fx * 7.2 + t * 0.92) * 0.32) * amp * 0.84;

    float aaF = 1.6 / max(res.y * 0.16, 85.0 * dpr);
    float fieldI = ambientA * (0.26 + 0.18 * prox);
    vec3 bedCol = mix(mix(c1, c2, 0.5 + 0.5 * fx), c3, 0.32 * (1.0 - abs(fx)));
    vec3 ambAcc = bedCol * exp(-dot(vec2(fx * 0.95, fy * 0.68), vec2(fx * 0.95, fy * 0.68)) * 2.2) * 0.16 * ambientA;

    float wPx = 0.011;
    float auraF = 0.16;
    ambAcc += c3 * (exp(-pow(abs(fy - y3) / auraF, 2.0)) * 0.45 + sstep(wPx + aaF, wPx - aaF, abs(fy - y3)) * 0.85) * fieldI * 0.78;
    ambAcc += c2 * (exp(-pow(abs(fy - y2) / auraF, 2.0)) * 0.48 + sstep(wPx + aaF, wPx - aaF, abs(fy - y2)) * 0.92) * fieldI * 0.88;
    ambAcc += c1 * (exp(-pow(abs(fy - y1) / auraF, 2.0)) * 0.52 + sstep(wPx + aaF, wPx - aaF, abs(fy - y1)) * 1.02) * fieldI;
    ambAcc += c0 * (exp(-pow(abs(fy - y0) / (auraF * 0.78), 2.0)) * 0.40 + sstep(wPx * 0.9 + aaF, wPx * 0.9 - aaF, abs(fy - y0)) * 0.90) * fieldI * 0.65;
    col += ambAcc * xEnv;
  }

  // Interactive SDF Liquid Glass Pill
  float pillAlpha = clamp(uPill.w, 0.0, 1.0);
  if (pillAlpha > 0.004) {
    vec2 pt = (pos - uPill.xy) / (dpr * max(uPill.z, 0.1));
    if (abs(pt.x) < 160.0 && abs(pt.y) < 64.0) {
      float px = 1.0 / (dpr * max(uPill.z, 0.1));
      float aa = px * 0.72;
      float edgeAa = px * 0.52;
      float width = uGeom.x, height = uGeom.y;
      float hoverT = clamp(uGeom.z, 0.0, 1.0);
      float progress = clamp(uGeom.w, 0.0, 1.0);
      int motion = int(floor(uMotion.x + 0.5));
      float level = uMotion.y;
      bool isPaused = uMotion.z > 0.5;
      int hoverZone = int(floor(uMotion.w + 0.5));
      float scrubPreview = uAmbient.z;
      float bootP = clamp(uAmbient.w, 0.0, 1.0);

      vec2 hs = vec2(width, height) * 0.5;
      float r = hs.y;
      float d = roundedBox(pt, hs, r);
      float shape = cov(d, edgeAa);

      bool isBoot = motion == 10;
      bool isReady = motion == 9;
      bool isVortex = isBoot || isReady;
      float readyShell = isVortex ? (isBoot ? 0.18 : sstep(0.08, 0.36, bootP)) : 1.0;
      float readyBloom = isReady ? sstep(0.42, 0.56, bootP) * (1.0 - sstep(0.78, 0.98, bootP)) : 0.0;

      vec3 pillRgb = col;
      vec3 readySwirl = vec3(0.0);

      if (isVortex) {
        float swirlEnv = isBoot ? 1.0 : sstep(0.0, 0.10, bootP) * (1.0 - sstep(0.30, 0.56, bootP));
        if (swirlEnv > 0.004) {
          float morphX = isBoot ? 0.0 : sstep(0.18, 0.52, bootP);
          vec2 spV = vec2(pt.x / mix(1.0, 2.2, morphX), pt.y);
          float rad = length(spV);
          float ang = atan(spV.y, spV.x);
          float spin = t * 7.4;
          float rPeak = isBoot ? 9.8 + 0.9 * sin(t * 3.2) : mix(9.8, 2.2, sstep(0.0, 0.46, bootP));
          float rEnv = sstep(0.4, 2.6, rad) * exp(-pow((rad - rPeak) / mix(4.6, 3.2, morphX), 2.0)) * sstep(13.6, 9.2, rad);
          float twist = (1.0 - 0.52 * morphX) * (4.4 / (rad + 2.3) + rad * 0.14);
          vec3 cols[4] = vec3[4](c0, c1, c2, c3);
          vec3 sw = vec3(0.0);
          for (int k = 0; k < 4; k++) {
            float ph = ang - spin + twist + float(k) * 1.5707963;
            float dAng = abs(atan(sin(ph), cos(ph)));
            float arcD = dAng * max(rad, 1.8);
            sw += cols[k] * (exp(-arcD * arcD / 0.85) + 0.36 * exp(-arcD * arcD / 4.2)) * rEnv;
          }
          float coreStr = isBoot ? 0.40 + 0.16 * sin(t * 4.5) : sstep(0.14, 0.42, bootP);
          sw += mix(c1, c0, 0.58) * exp(-rad * rad / 9.5) * coreStr * 0.95;
          sw *= swirlEnv * glowK;
          readySwirl = sw;
          pillRgb += sw * 0.88 * (1.0 - shape * readyShell);
        }
        if (readyBloom > 0.004) {
          float haloD = max(d, 0.0);
          pillRgb += mix(c1, c2, 0.45) * exp(-haloD * haloD / 12.0) * 0.45 * readyBloom * glowK * (1.0 - shape);
        }
      }

      float haloOut = max(d, 0.0);
      pillRgb += mix(c1, c2, 0.5) * exp(-haloOut * haloOut / 28.0) * (0.11 + 0.08 * level) * readyShell * (1.0 - shape);

      float shadow = (0.52 * falloff(roundedBox(pt - vec2(0.0, 1.1), hs, r), 1.5) + 0.24 * falloff(roundedBox(pt - vec2(0.0, 3.0), hs, r), 5.2)) * readyShell * (1.0 - shape);
      pillRgb *= (1.0 - shadow * 0.72);

      vec3 bodyCol = mix(vec3(0.068, 0.072, 0.088), vec3(0.022, 0.025, 0.034), clamp((pt.y + hs.y) / max(height, 1.0), 0.0, 1.0));
      pillRgb = mix(pillRgb, bodyCol, 0.96 * shape * readyShell);
      pillRgb = mix(pillRgb, vec3(0.0), 0.52 * cov(abs(d - 0.25) - 0.25, edgeAa) * readyShell);

      float span = max(hs.x - 8.5, 1.0);
      float nx = pt.x / span;
      float insideX = sstep(1.05, 0.80, abs(nx));
      float env = pow(max(0.0, 1.0 - nx * nx), 0.88);
      float ribbonVis = 1.0 - 0.84 * hoverT;
      float tickCell = ((pt.x + 2.0) - 4.0 * floor((pt.x + 2.0) / 4.0)) - 2.0;
      float tickMask = cov(abs(tickCell) - 0.24, aa) * cov(abs(pt.y) - 1.2, aa) * insideX;
      pillRgb = mix(pillRgb, vec3(0.86, 0.90, 0.96), 0.07 * ribbonVis * tickMask * shape * readyShell);

      vec3 lightAcc = vec3(0.0);
      float maxY = hs.y - 3.3;
      float gt = clamp(length(pt * vec2(0.68, 1.45)) / (38.0 + 16.0 * level), 0.0, 1.0);
      vec3 bed = mix(mix(c1, c2, 0.5 + 0.5 * nx), c3, 0.35 * (1.0 - abs(nx)));
      lightAcc += bed * (0.05 + 0.085 * level) * glowK * (1.0 - gt) * (1.0 - gt) * (0.35 + 0.65 * ribbonVis);

      if (ribbonVis > 0.02) {
        if (motion == 3) {
          float br = 0.82 + 0.18 * sin(t * 1.3);
          drawStrand(lightAcc, abs(pt.y - cos(nx * 2.8 + 0.2) * 2.5 * br * env), 0.0, 0.48, 1.8, c3, 0.68 * insideX * ribbonVis, glowK, aa);
          drawStrand(lightAcc, abs(pt.y + sin(nx * 5.0 + 0.8) * 3.4 * br * env), 0.0, 0.50, 1.8, c2, 0.74 * insideX * ribbonVis, glowK, aa);
          drawStrand(lightAcc, abs(pt.y - sin(nx * 3.4 - 1.1) * 4.2 * br * env), 0.0, 0.52, 1.8, c1, 0.80 * insideX * ribbonVis, glowK, aa);
          drawStrand(lightAcc, abs(pt.y - sin(nx * 4.2 + 0.3) * 3.1 * br * env), 0.0, 0.56, 1.6, c0, 0.86 * insideX * ribbonVis, glowK, aa);
        } else if (motion == 2) {
          float head = fract(t * 0.55) * 2.5 - 1.25;
          float pkt = 0.34 + 0.76 * exp(-pow((nx - head) * 2.1, 2.0));
          float tt = t * 3.8;
          drawStrand(lightAcc, abs(pt.y - sin(nx * 5.2 - tt + 4.7124) * 5.2 * pkt * env), 0.0, 0.54, 1.85, c3, 0.92 * pkt * insideX * ribbonVis, glowK, aa);
          drawStrand(lightAcc, abs(pt.y - sin(nx * 5.2 - tt + 3.1416) * 5.2 * pkt * env), 0.0, 0.56, 1.85, c2, 0.96 * pkt * insideX * ribbonVis, glowK, aa);
          drawStrand(lightAcc, abs(pt.y - sin(nx * 5.2 - tt + 1.5708) * 5.2 * pkt * env), 0.0, 0.58, 1.85, c1, 0.98 * pkt * insideX * ribbonVis, glowK, aa);
          drawStrand(lightAcc, abs(pt.y - sin(nx * 5.2 - tt) * 5.2 * pkt * env), 0.0, 0.60, 1.65, c0, 1.02 * pkt * insideX * ribbonVis, glowK, aa);
        } else if (motion == 10) {
          lightAcc += readySwirl * 1.05;
        } else if (motion == 9) {
          lightAcc += readySwirl * 0.85;
          float ribbonIn = sstep(0.28, 0.52, bootP);
          float wf = exp(-pow((abs(nx) - max(bootP - 0.42, 0.0) * 3.1) * 4.0, 2.0)) * sstep(0.40, 0.48, bootP) * (1.0 - sstep(0.80, 0.98, bootP));
          lightAcc += vec3(0.08, 0.98, 0.60) * (0.28 * readyBloom + 0.38 * wf) * (1.0 - 0.42 * abs(nx)) * exp(-pt.y * pt.y / 48.0) * glowK;
          if (ribbonIn > 0.005) {
            float ampB = (1.0 - sstep(0.30, 0.62, bootP)) * 4.6 + (1.7 * readyBloom + 1.8 * wf);
            float inten = ribbonIn * (0.50 + 0.72 * readyBloom + 0.58 * wf) * insideX;
            float boostG = glowK * (1.0 + 0.95 * readyBloom + 0.65 * wf);
            drawStrand(lightAcc, abs(pt.y - cos(nx * 3.4 - t * 4.4) * ampB * 0.62 * env), 0.0, 0.48, 2.2, c3, inten * 0.75, boostG, aa);
            drawStrand(lightAcc, abs(pt.y - sin(nx * 4.2 + t * 5.0) * ampB * 0.82 * env), 0.0, 0.56, 2.5, c2, inten * 0.98, boostG, aa);
            drawStrand(lightAcc, abs(pt.y + sin(nx * 4.8 - t * 5.6) * ampB * 0.95 * env), 0.0, 0.64, 2.6, c1, inten * 1.15, boostG, aa);
            drawStrand(lightAcc, abs(pt.y - sin(nx * 5.6 + t * 6.2) * ampB * 0.58 * env), 0.0, 0.54, 1.8, c0, inten * 1.02, boostG, aa);
          }
        } else {
          float ampRaw = motion == 1 ? synthEnv(abs(nx) * 1.2, t * 1.15) : synthEnv(nx * 0.9, t);
          float amp = ampRaw * (0.45 + 0.55 * level) * env;
          float dir = motion == 1 ? 1.0 : -1.0;
          float w3 = (sin(nx * 4.2 + t * 4.6 * dir + 4.4) * 0.72 + cos(nx * 7.8 - t * 3.1) * 0.28) * amp * (maxY * 0.94);
          float w2 = (sin(nx * 5.4 - t * 5.6 + 2.8) * 0.70 - cos(nx * 9.2 + t * 3.6) * 0.30) * amp * (maxY * 0.92);
          float w1 = (cos(nx * 4.8 + t * 5.2 * dir + 1.2) * 0.74 + sin(nx * 8.6 - t * 4.0) * 0.26) * amp * (maxY * 0.96);
          float w0 = (sin(nx * 6.2 - t * 6.0) * 0.68 + sin(nx * 10.6 + t * 4.3 * dir) * 0.32) * amp * (maxY * 0.88);
          drawStrand(lightAcc, abs(pt.y - w3), 0.0, 0.54, 1.95, c3, 0.92 * insideX * ribbonVis, glowK, aa);
          drawStrand(lightAcc, abs(pt.y - w2), 0.0, 0.56, 1.90, c2, 0.96 * insideX * ribbonVis, glowK, aa);
          drawStrand(lightAcc, abs(pt.y - w1), 0.0, 0.58, 1.85, c1, 1.00 * insideX * ribbonVis, glowK, aa);
          drawStrand(lightAcc, abs(pt.y - w0), 0.0, 0.60, 1.60, c0, 1.04 * insideX * ribbonVis, glowK, aa);
        }
        if ((motion == 0 || motion == 3) && progress > 0.001) {
          float progX = mix(-hs.x + 12.0, hs.x - 12.0, progress);
          float inProg = sstep(progX + 1.0, progX - 1.0, pt.x) * sstep(-hs.x + 11.0, -hs.x + 12.4, pt.x);
          vec3 pCol = mix(c1, c2, clamp((pt.x + hs.x) / max(width, 1.0), 0.0, 1.0));
          lightAcc += mix(pCol, c0, 0.28) * 0.68 * ribbonVis * inProg * cov(abs(pt.y - (hs.y - 1.35)) - 0.38, aa);
        }
      }

      pillRgb += (lightAcc / (vec3(1.0) + lightAcc * 0.38)) * shape;

      if (hoverT > 0.01) {
        float uiA = sstep(0.15, 0.95, hoverT) * shape;
        vec2 pPause = pt - vec2(BTN_PAUSE_X, 0.0);
        float pauseHot = hoverZone == 1 ? 1.0 : 0.0;
        pillRgb = mix(pillRgb, vec3(1.0), (0.07 + 0.15 * pauseHot) * cov(length(pPause) - 9.5, aa) * uiA);
        float pauseSd = isPaused ? sdPlayGlyph(pPause) : sdPauseGlyph(pPause);
        pillRgb = mix(pillRgb, mix(vec3(0.90, 0.93, 0.98), mix(c1, vec3(1.0), 0.45), pauseHot), 0.96 * cov(pauseSd, aa) * uiA);

        float railLen = RAIL_RIGHT_X - RAIL_LEFT_X;
        float railMid = (RAIL_LEFT_X + RAIL_RIGHT_X) * 0.5;
        float railHot = hoverZone == 2 ? 1.0 : 0.0;
        float railHH = mix(1.35, 1.85, railHot);
        pillRgb = mix(pillRgb, vec3(1.0), (0.14 + 0.07 * railHot) * cov(roundedBox(pt - vec2(railMid, 0.0), vec2(railLen * 0.5, railHH), railHH), aa) * uiA);

        float fillX = mix(RAIL_LEFT_X, RAIL_RIGHT_X, progress);
        float fillW = max(fillX - RAIL_LEFT_X, 0.0);
        if (fillW > 0.2) {
          float fillSd = roundedBox(pt - vec2(RAIL_LEFT_X + fillW * 0.5, 0.0), vec2(fillW * 0.5, railHH), railHH);
          vec3 fillCol = mix(c1, c2, clamp((pt.x - RAIL_LEFT_X) / max(railLen, 1.0), 0.0, 1.0));
          pillRgb = mix(pillRgb, mix(fillCol, c0, 0.22), 0.96 * cov(fillSd, aa) * uiA);
        }
        if (scrubPreview >= 0.0) {
          float prevX = mix(RAIL_LEFT_X, RAIL_RIGHT_X, scrubPreview);
          pillRgb = mix(pillRgb, c0, 0.50 * cov(roundedBox(pt - vec2(prevX, 0.0), vec2(0.65, 4.2), 0.65), aa) * uiA);
        }
        float knobD = length(pt - vec2(fillX, 0.0)) - mix(3.1, 4.1, railHot);
        pillRgb = mix(pillRgb, c0, 0.98 * cov(knobD, aa) * uiA);

        vec2 pBack = pt - vec2(BTN_BACK1S_X, 0.0);
        float backHot = hoverZone == 3 ? 1.0 : 0.0;
        pillRgb = mix(pillRgb, vec3(1.0), (0.05 + 0.14 * backHot) * cov(length(pBack) - 8.5, aa) * uiA);
        pillRgb = mix(pillRgb, mix(vec3(0.84, 0.88, 0.94), mix(c2, vec3(1.0), 0.45), backHot), 0.94 * cov(sdBack1sGlyph(pBack), aa) * uiA);

        vec2 pSkip = pt - vec2(BTN_SKIP_X, 0.0);
        float skipHot = hoverZone == 4 ? 1.0 : 0.0;
        pillRgb = mix(pillRgb, vec3(1.0), (0.05 + 0.14 * skipHot) * cov(length(pSkip) - 8.5, aa) * uiA);
        pillRgb = mix(pillRgb, mix(vec3(0.84, 0.88, 0.94), mix(c1, vec3(1.0), 0.45), skipHot), 0.94 * cov(sdSkipGlyph(pSkip), aa) * uiA);
      }

      vec2 n = roundedBoxNormal(pt, hs, r);
      float top = clamp(-n.y, 0.0, 1.0);
      float bot = clamp(n.y, 0.0, 1.0);
      float rimLine = cov(abs(d + 0.28) - 0.28, edgeAa);
      vec3 baseRim = mix(vec3(0.96, 0.98, 1.0), mix(c1, c2, 0.5 + 0.5 * nx), 0.18);
      vec3 rimCol = mix(baseRim, vec3(0.34, 1.0, 0.72), 0.62 * readyBloom);
      float lit = (0.06 + (0.50 + 0.30 * readyBloom) * pow(top, 1.8) + (0.03 + 0.16 * readyBloom) * bot) * readyShell;
      pillRgb = mix(pillRgb, rimCol, clamp(lit * rimLine, 0.0, 1.0));

      col = mix(col, pillRgb, pillAlpha);
    }
  }

  // Vignette + filmic shoulder + 12fps grain
  vec2 vd = (uv - 0.5) * vec2(res.x / max(res.y, 1.0), 1.0);
  col *= (1.0 - 0.26 * smoothstep(0.32, 1.25, length(vd)));
  vec3 x = max(col, vec3(0.0));
  col = x * (1.0 + x * 0.08) / (1.0 + x * 0.30) * 1.2037;
  float tick = floor(t * 12.0);
  float gr = hash21(pos + vec2(tick * 37.0, tick * 91.0)) - 0.5;
  col += gr * uC3.w * (1.0 - 0.55 * dot(col, vec3(0.333)));

  outColor = vec4(clamp(col, vec3(0.0), vec3(1.0)), 1.0);
}
`;

export function createWebGL2Stage(canvas: HTMLCanvasElement): StageRenderer | null {
  const rawGl = canvas.getContext("webgl2", {
    alpha: false,
    antialias: false,
    depth: false,
    stencil: false,
    preserveDrawingBuffer: false,
    powerPreference: "high-performance",
  });
  if (!rawGl) return null;
  const gl: WebGL2RenderingContext = rawGl;

  const compile = (type: number, src: string) => {
    const sh = gl.createShader(type);
    if (!sh) throw new Error("createShader failed");
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
      const log = gl.getShaderInfoLog(sh) || "unknown error";
      gl.deleteShader(sh);
      throw new Error(log);
    }
    return sh;
  };

  const prog = gl.createProgram();
  if (!prog) return null;
  try {
    const vs = compile(gl.VERTEX_SHADER, VERT_GLSL);
    const fs = compile(gl.FRAGMENT_SHADER, FRAG_GLSL);
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    gl.deleteShader(vs);
    gl.deleteShader(fs);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
      throw new Error(gl.getProgramInfoLog(prog) || "link failed");
    }
  } catch (err) {
    console.warn("WebGL2 fallback shader failed:", err);
    gl.deleteProgram(prog);
    return null;
  }

  const vao = gl.createVertexArray();
  const loc = {
    uScreen: gl.getUniformLocation(prog, "uScreen"),
    uPill: gl.getUniformLocation(prog, "uPill"),
    uGeom: gl.getUniformLocation(prog, "uGeom"),
    uMotion: gl.getUniformLocation(prog, "uMotion"),
    uCursor: gl.getUniformLocation(prog, "uCursor"),
    uAmbient: gl.getUniformLocation(prog, "uAmbient"),
    uC0: gl.getUniformLocation(prog, "uC0"),
    uC1: gl.getUniformLocation(prog, "uC1"),
    uC2: gl.getUniformLocation(prog, "uC2"),
    uC3: gl.getUniformLocation(prog, "uC3"),
  };

  let width = 0;
  let height = 0;
  let currentScale = 1;
  let destroyed = false;

  function resize(cssWidth: number, cssHeight: number, dpr: number) {
    if (destroyed || cssWidth <= 0 || cssHeight <= 0) return;
    let scale = Math.min(dpr || 1, 2);
    const pixels = cssWidth * cssHeight * scale * scale;
    if (pixels > MAX_PIXELS) scale *= Math.sqrt(MAX_PIXELS / pixels);
    const w = Math.max(2, Math.round(cssWidth * scale));
    const h = Math.max(2, Math.round(cssHeight * scale));
    currentScale = scale;
    if (w === width && h === height) return;
    width = w;
    height = h;
    canvas.width = w;
    canvas.height = h;
    gl.viewport(0, 0, w, h);
  }

  function render(s: StageFrameState) {
    if (destroyed || width <= 0 || height <= 0) return;
    const sc = currentScale;
    gl.useProgram(prog);
    gl.bindVertexArray(vao);
    gl.uniform4f(loc.uScreen, width, height, sc, s.time);
    gl.uniform4f(loc.uPill, s.pillCx * sc, s.pillCy * sc, s.pillScale, s.pillAlpha);
    gl.uniform4f(loc.uGeom, s.widthPt, s.heightPt, s.hoverT, s.progress);
    gl.uniform4f(loc.uMotion, s.motionCode, s.level, s.isPaused ? 1 : 0, s.hoverZone);
    gl.uniform4f(loc.uCursor, s.cursorX * sc, s.cursorY * sc, s.cursorStrength, s.scrollProgress);
    gl.uniform4f(loc.uAmbient, s.ambientAlpha, s.fieldY * sc, s.scrubPreview, s.bootProgress);
    gl.uniform4f(loc.uC0, s.c0[0], s.c0[1], s.c0[2], s.chroma);
    gl.uniform4f(loc.uC1, s.c1[0], s.c1[1], s.c1[2], s.glow);
    gl.uniform4f(loc.uC2, s.c2[0], s.c2[1], s.c2[2], s.halation);
    gl.uniform4f(loc.uC3, s.c3[0], s.c3[1], s.c3[2], s.grain);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  function destroy() {
    if (destroyed) return;
    destroyed = true;
    gl.deleteVertexArray(vao);
    gl.deleteProgram(prog);
  }

  return { backend: "webgl2", resize, render, destroy };
}
