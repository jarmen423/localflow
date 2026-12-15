"""Local HTML color/chord customizer for `localflow-pill` (`localflow-agent --color-picker`).

Spins up a tiny ephemeral localhost HTTP server ONLY while the user is
tweaking colors (0 MB RAM when closed). Features:
  - Live WebGL2 Harmonic Ribbon preview matching the native WGSL shader
  - Clickable 4-ribbon color pickers for every pill state
  - Curated 4-color optical chords AND Two-Tone presets
  - Chroma, Phosphor Glow, Ribbon Count (2-4), and Top/Bottom placement controls
  - Live push to any running `localflow-pill` via localhost TCP (`127.0.0.1:47821`)
  - Saves cleanly to `~/.localflow/pill-theme.json`
"""

from __future__ import annotations

import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional

from .config import CONFIG_DIR, log_info
from .pill_client import DEFAULT_PILL_TCP_PORT, notify_running_pill

THEME_FILE = CONFIG_DIR / "pill-theme.json"

DEFAULT_STATE_CHORDS: dict[str, list[str]] = {
    "dictating": ["#F8FAFC", "#FF9E2C", "#FF3B6B", "#8B5CF6"],
    "speaking": ["#F8FAFC", "#22D3EE", "#34D399", "#A78BFA"],
    "transcribing": ["#F8FAFC", "#FDE68A", "#7DD3FC", "#FDA4AF"],
    "refining": ["#F8FAFC", "#38BDF8", "#E879F9", "#FBBF24"],
    "paused": ["#F8FAFC", "#F59E0B", "#6366F1", "#FDE047"],
    "unheard": ["#F8FAFC", "#3B82F6", "#2DD4BF", "#A78BFA"],
    "done": ["#F8FAFC", "#10B981", "#22D3EE", "#FDE047"],
    "ready": ["#F8FAFC", "#10B981", "#34D399", "#22D3EE"],
    "error": ["#F8FAFC", "#F43F5E", "#FB923C", "#EC4899"],
    "wake_armed": ["#F8FAFC", "#38BDF8", "#818CF8", "#94A3B8"],
    "translating": ["#F8FAFC", "#14B8A6", "#FBBF24", "#FB7185"],
}


def load_theme() -> dict:
    base = {
        "ribbon_count": 4,
        "chroma": 1.25,
        "glow": 1.15,
        "position": "bottom",
        "states": {k: list(v) for k, v in DEFAULT_STATE_CHORDS.items()},
    }
    if THEME_FILE.is_file():
        try:
            saved = json.loads(THEME_FILE.read_text(encoding="utf-8"))
            for key in ("ribbon_count", "chroma", "glow", "position"):
                if key in saved:
                    base[key] = saved[key]
            for st, hexes in (saved.get("states") or {}).items():
                if isinstance(hexes, list) and len(hexes) == 4:
                    base["states"][st] = [str(h) for h in hexes]
        except Exception:
            pass
    return base


def save_theme(theme: dict) -> Path:
    THEME_FILE.parent.mkdir(parents=True, exist_ok=True)
    THEME_FILE.write_text(json.dumps(theme, indent=2) + "\n", encoding="utf-8")
    notify_running_pill({"cmd": "reload_theme"}, port=DEFAULT_PILL_TCP_PORT)
    return THEME_FILE


def _build_html() -> str:
    return r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>LocalFlow Pill — Color &amp; Chord Customizer</title>
<style>
  :root {
    --bg: #0f1117;
    --card: #161922;
    --card2: #1c202c;
    --border: rgba(255,255,255,0.09);
    --fg: #eef1f7;
    --muted: #8b94a8;
    --accent: #38bdf8;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    padding: 28px 20px 44px;
    background: var(--bg);
    color: var(--fg);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  }
  .container {
    max-width: 860px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 12px;
  }
  h1 { margin: 0; font-size: 20px; font-weight: 650; letter-spacing: -0.02em; }
  .sub { margin: 4px 0 0; font-size: 13px; color: var(--muted); }
  .actions { display: flex; gap: 8px; flex-wrap: wrap; }
  button {
    appearance: none;
    border: 1px solid var(--border);
    background: var(--card2);
    color: var(--fg);
    font-family: inherit;
    font-size: 12.5px;
    font-weight: 550;
    padding: 8px 14px;
    border-radius: 999px;
    cursor: pointer;
    transition: all 0.15s ease;
  }
  button:hover { border-color: rgba(255,255,255,0.28); }
  button.primary {
    background: linear-gradient(135deg, #22d3ee, #3b82f6);
    color: #06101b;
    border-color: transparent;
    font-weight: 650;
  }
  button.chip { padding: 5px 11px; font-size: 11.5px; }
  button.chip.active { background: #2563eb; border-color: transparent; color: #fff; }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 16px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  .stage {
    position: relative;
    height: 164px;
    border-radius: 12px;
    background: radial-gradient(circle at 50% 0%, #1d212e 0%, #0d0f15 75%);
    border: 1px solid rgba(255,255,255,0.07);
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .stage.light { background: #f3f5f9; border-color: rgba(15,23,42,0.12); }
  #previewCanvas { width: 420px; height: 128px; display: block; }
  .state-pills { display: flex; flex-wrap: wrap; gap: 6px; }
  .pickers {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 10px;
  }
  @media (max-width: 600px) { .pickers { grid-template-columns: repeat(2, 1fr); } }
  .picker {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 9px 11px;
    border-radius: 10px;
    background: var(--card2);
    border: 1px solid var(--border);
    cursor: pointer;
  }
  .picker input[type="color"] {
    width: 28px; height: 28px; border: none; padding: 0; background: none; cursor: pointer;
  }
  .picker .meta { display: flex; flex-direction: column; }
  .picker .name { font-size: 11.5px; font-weight: 600; }
  .picker .hex { font-size: 11px; font-family: ui-monospace, monospace; color: var(--muted); }
  .sliders {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px;
  }
  @media (max-width: 640px) { .sliders { grid-template-columns: 1fr; } }
  .slider-box {
    display: flex; flex-direction: column; gap: 6px;
    padding: 10px 12px; border-radius: 10px; background: var(--card2); border: 1px solid var(--border);
  }
  .slider-top { display: flex; justify-content: space-between; font-size: 11.5px; }
  .slider-top span:last-child { font-family: ui-monospace, monospace; color: var(--muted); }
  .presets { display: flex; flex-wrap: wrap; gap: 7px; }
  .preset-btn {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 6px 11px; font-size: 11.5px;
  }
  .dots { display: inline-flex; gap: 3px; }
  .dot { width: 8px; height: 8px; border-radius: 50%; border: 1px solid rgba(255,255,255,0.2); }
  .toast {
    font-size: 12px; color: #34d399; min-height: 18px;
  }
</style>
</head>
<body>
<div class="container">
  <header>
    <div>
      <h1>LocalFlow Pill — Color &amp; Chord Customizer</h1>
      <p class="sub">Customize all 4 optical ribbons per state. Saves to <code>~/.localflow/pill-theme.json</code> and updates the live pill instantly.</p>
    </div>
    <div class="actions">
      <button id="bgToggle">Light Backdrop</button>
      <button id="resetBtn">Reset Defaults</button>
      <button class="primary" id="saveBtn">Save &amp; Apply</button>
    </div>
  </header>

  <div class="card">
    <div class="state-pills" id="statePills"></div>
    <div class="stage" id="stage">
      <canvas id="previewCanvas"></canvas>
    </div>
    <div class="pickers" id="pickers"></div>
    <div class="sliders">
      <label class="slider-box">
        <div class="slider-top"><span>Chroma Saturation</span><span id="chromaVal">1.25</span></div>
        <input type="range" id="chromaRange" min="0.4" max="1.7" step="0.05" value="1.25" />
      </label>
      <label class="slider-box">
        <div class="slider-top"><span>Phosphor Glow</span><span id="glowVal">1.15</span></div>
        <input type="range" id="glowRange" min="0.5" max="1.8" step="0.05" value="1.15" />
      </label>
      <label class="slider-box">
        <div class="slider-top"><span>Screen Edge &amp; Ribbons</span><span id="posVal">Bottom · 4</span></div>
        <div style="display:flex; gap:6px;">
          <button type="button" class="chip" id="posToggle">Bottom</button>
          <button type="button" class="chip" id="ribToggle">4 Ribbons</button>
        </div>
      </label>
    </div>
    <div>
      <div style="font-size:11.5px; color:var(--muted); margin-bottom:8px;">Quick Chords (applies to selected state):</div>
      <div class="presets" id="presets"></div>
    </div>
    <div class="toast" id="toast"></div>
  </div>
</div>

<script>
(async function() {
  const STATE_META = [
    { key: 'speaking', label: 'Speaking (TTS)', motion: 0, width: 120 },
    { key: 'dictating', label: 'Dictating (Mic)', motion: 1, width: 120 },
    { key: 'refining', label: 'Refining (LLM)', motion: 2, width: 92 },
    { key: 'transcribing', label: 'Transcribing', motion: 5, width: 88 },
    { key: 'paused', label: 'Paused', motion: 3, width: 104 },
    { key: 'unheard', label: 'Unheard', motion: 4, width: 74 },
    { key: 'done', label: 'Done', motion: 6, width: 96 },
    { key: 'ready', label: 'Ready (Startup)', motion: 6, width: 116 },
    { key: 'error', label: 'Error / Saved', motion: 7, width: 96 },
    { key: 'translating', label: 'Translating', motion: 1, width: 120 },
    { key: 'wake_armed', label: 'Wake Armed', motion: 8, width: 74 },
  ];

  const PRESETS = [
    { name: 'Aurora (4-Color)', hex: ['#F8FAFC','#22D3EE','#34D399','#A78BFA'] },
    { name: 'Ember Prism (4-Color)', hex: ['#F8FAFC','#FF9E2C','#FF3B6B','#8B5CF6'] },
    { name: 'Solar Counterpoint', hex: ['#F8FAFC','#FBBF24','#F43F5E','#22D3EE'] },
    { name: 'Optical Prism', hex: ['#F8FAFC','#38BDF8','#E879F9','#FBBF24'] },
    { name: 'Reef & Coral', hex: ['#F8FAFC','#2DD4BF','#3B82F6','#FB7185'] },
    { name: 'Two-Tone Cyan/Mint', hex: ['#F8FAFC','#22D3EE','#34D399','#0EA5E9'] },
    { name: 'Two-Tone Amber/Coral', hex: ['#F8FAFC','#FF9E2C','#FF4D6D','#D93B58'] },
    { name: 'Monochrome Silver', hex: ['#FFFFFF','#CBD5E1','#94A3B8','#64748B'] },
  ];

  let theme = await fetch('/api/theme').then(r => r.json());
  let selected = 'speaking';

  function hexToRgb(h) {
    const n = parseInt((h || '#ffffff').replace('#',''), 16);
    return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
  }

  let previewTimer = null;
  function pushLivePreview() {
    clearTimeout(previewTimer);
    previewTimer = setTimeout(() => {
      fetch('/api/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ theme, state: selected }),
      }).catch(() => {});
    }, 60);
  }

  // Render state selector chips
  const statePillsEl = document.getElementById('statePills');
  function renderStatePills() {
    statePillsEl.innerHTML = '';
    STATE_META.forEach(s => {
      const b = document.createElement('button');
      b.className = 'chip' + (s.key === selected ? ' active' : '');
      b.textContent = s.label;
      b.onclick = () => { selected = s.key; renderStatePills(); renderPickers(); pushLivePreview(); };
      statePillsEl.appendChild(b);
    });
  }

  // Render 4 ribbon color pickers
  const pickersEl = document.getElementById('pickers');
  function renderPickers() {
    const hexes = theme.states[selected] || ['#F8FAFC','#22D3EE','#34D399','#A78BFA'];
    pickersEl.innerHTML = '';
    hexes.forEach((h, i) => {
      const lbl = document.createElement('label');
      lbl.className = 'picker';
      lbl.innerHTML = `
        <input type="color" value="${h}" />
        <div class="meta">
          <span class="name">Ribbon ${i + 1}${i === 0 ? ' (Lead)' : ''}</span>
          <span class="hex">${h.toUpperCase()}</span>
        </div>`;
      const inp = lbl.querySelector('input');
      const hexSpan = lbl.querySelector('.hex');
      inp.addEventListener('input', (e) => {
        theme.states[selected][i] = e.target.value.toUpperCase();
        hexSpan.textContent = theme.states[selected][i];
        pushLivePreview();
      });
      pickersEl.appendChild(lbl);
    });
  }

  // Presets
  const presetsEl = document.getElementById('presets');
  PRESETS.forEach(p => {
    const b = document.createElement('button');
    b.className = 'preset-btn';
    b.innerHTML = `<span class="dots">${p.hex.map(h => `<span class="dot" style="background:${h}"></span>`).join('')}</span>${p.name}`;
    b.onclick = () => {
      theme.states[selected] = [...p.hex];
      renderPickers();
      pushLivePreview();
    };
    presetsEl.appendChild(b);
  });

  // Sliders & toggles
  const chromaRange = document.getElementById('chromaRange');
  const glowRange = document.getElementById('glowRange');
  const chromaVal = document.getElementById('chromaVal');
  const glowVal = document.getElementById('glowVal');
  const posVal = document.getElementById('posVal');
  const posToggle = document.getElementById('posToggle');
  const ribToggle = document.getElementById('ribToggle');

  function syncControls() {
    chromaRange.value = theme.chroma;
    glowRange.value = theme.glow;
    chromaVal.textContent = Number(theme.chroma).toFixed(2);
    glowVal.textContent = Number(theme.glow).toFixed(2);
    posToggle.textContent = theme.position === 'top' ? 'Top' : 'Bottom';
    ribToggle.textContent = `${theme.ribbon_count} Ribbons`;
    posVal.textContent = `${posToggle.textContent} · ${theme.ribbon_count}`;
  }
  chromaRange.oninput = () => { theme.chroma = parseFloat(chromaRange.value); syncControls(); pushLivePreview(); };
  glowRange.oninput = () => { theme.glow = parseFloat(glowRange.value); syncControls(); pushLivePreview(); };
  posToggle.onclick = () => { theme.position = theme.position === 'top' ? 'bottom' : 'top'; syncControls(); pushLivePreview(); };
  ribToggle.onclick = () => { theme.ribbon_count = theme.ribbon_count >= 4 ? 3 : 4; syncControls(); pushLivePreview(); };

  document.getElementById('bgToggle').onclick = (e) => {
    const light = document.getElementById('stage').classList.toggle('light');
    e.target.textContent = light ? 'Dark Backdrop' : 'Light Backdrop';
  };
  document.getElementById('resetBtn').onclick = async () => {
    theme = await fetch('/api/reset', { method: 'POST' }).then(r => r.json());
    renderPickers(); syncControls(); pushLivePreview();
    document.getElementById('toast').textContent = 'Reset to curated 4-color defaults.';
  };
  document.getElementById('saveBtn').onclick = async () => {
    const res = await fetch('/api/save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(theme),
    }).then(r => r.json());
    document.getElementById('toast').textContent = `Saved to ${res.path} — live pill updated!`;
  };

  window.addEventListener('pagehide', () => {
    if (navigator.sendBeacon) {
      navigator.sendBeacon('/api/bye', '{}');
    }
  });

  renderStatePills();
  renderPickers();
  syncControls();

  // Live WebGL2 Preview (matches native WGSL shader!)
  const canvas = document.getElementById('previewCanvas');
  const gl = canvas.getContext('webgl2', { alpha: true, premultipliedAlpha: true });
  const VS = `#version 300 es
    out vec2 vUv;
    void main() {
      vec2 p = vec2(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0);
      vUv = vec2(p.x * 0.5 + 0.5, 0.5 - p.y * 0.5);
      gl_Position = vec4(p, 0.0, 1.0);
    }`;
  const FS = `#version 300 es
    precision highp float;
    in vec2 vUv;
    out vec4 fragColor;
    uniform vec2 uRes; uniform float uDpr; uniform float uWidth; uniform float uTime;
    uniform float uChroma; uniform float uGlow; uniform int uRibbons; uniform int uMotion;
    uniform vec3 uC0; uniform vec3 uC1; uniform vec3 uC2; uniform vec3 uC3;
    float sstep(float a,float b,float x){float t=clamp((x-a)/(b-a),0.0,1.0);return t*t*(3.0-2.0*t);}
    float rbox(vec2 p,vec2 hs,float r){vec2 q=abs(p)-hs+r;return length(max(q,0.0))+min(max(q.x,q.y),0.0)-r;}
    vec2 rnorm(vec2 p,vec2 hs,float r){float e=0.25;vec2 g=vec2(rbox(p+vec2(e,0.0),hs,r)-rbox(p-vec2(e,0.0),hs,r),rbox(p+vec2(0.0,e),hs,r)-rbox(p-vec2(0.0,e),hs,r));float l=length(g);return l<1e-5?vec2(0.0,-1.0):g/l;}
    float cov(float d,float aa){return sstep(aa,-aa,d);}
    void comp(inout vec4 dst,vec3 c,float aIn){float a=clamp(aIn,0.0,1.0);dst=vec4(c*a+dst.rgb*(1.0-a),a+dst.a*(1.0-a));}
    vec3 tc(vec3 c,float k){float l=dot(c,vec3(0.2126,0.7152,0.0722));return clamp(mix(vec3(l),c,k),0.0,1.0);}
    void strand(inout vec3 acc,float yd,float sl,float th,float aw,vec3 c,float inten,float gk,float aa){
      float perp=yd/sqrt(1.0+sl*sl);
      float h=exp(-perp*perp/(aw*aw))*0.48*gk*inten + exp(-perp*perp/((aw*2.1)*(aw*2.1)))*0.14*gk*inten;
      float co=cov(perp-th,aa)*inten;
      float lift=exp(-perp*perp/max(th*th*0.42,0.04))*0.18*inten;
      acc+=c*(h+co*1.12)+vec3(1.0)*lift;
    }
    void main(){
      vec2 pos=vUv*uRes;
      float sc=1.9;
      vec2 pt=(pos-uRes*0.5)/(uDpr*sc);
      float px=1.0/(uDpr*sc); float aa=px*0.7; float eaa=px*0.5;
      vec2 hs=vec2(uWidth,26.0)*0.5; float r=hs.y;
      float d=rbox(pt,hs,r); float sh=cov(d,eaa);
      vec4 res=vec4(0.0);
      float cd=rbox(pt-vec2(0.0,0.95),hs,r); float ad=rbox(pt-vec2(0.0,2.6),hs,r);
      comp(res,vec3(0.0),(0.44*(0.5-0.5*tanh(clamp(cd/1.35,-8.0,8.0)))+0.17*(0.5-0.5*tanh(clamp(ad/4.4,-8.0,8.0))))*(1.0-sh));
      comp(res,mix(vec3(0.068,0.07,0.084),vec3(0.024,0.026,0.033),clamp((pt.y+hs.y)/26.0,0.0,1.0)),0.965*sh);
      comp(res,vec3(0.0),0.56*cov(abs(d-0.25)-0.25,eaa));
      vec3 c0=tc(uC0,uChroma), c1=tc(uC1,uChroma), c2=tc(uC2,uChroma), c3=tc(uC3,uChroma);
      float span=max(hs.x-8.5,1.0); float nx=pt.x/span;
      float inX=sstep(1.05,0.8,abs(nx)); float env=pow(max(0.0,1.0-nx*nx),0.88);
      vec3 acc=vec3(0.0);
      float maxY=hs.y-3.3;
      float amp=(0.55+0.32*sin(uTime*3.6)+0.13*cos(uTime*6.2))*env;
      float dir=uMotion==1?1.0:-1.0;
      float w3=(sin(nx*4.2+uTime*4.6*dir+4.4)*0.72+cos(nx*7.8-uTime*3.1)*0.28)*amp*maxY*0.94;
      float w2=(sin(nx*5.4-uTime*5.6+2.8)*0.70-cos(nx*9.2+uTime*3.6)*0.30)*amp*maxY*0.92;
      float w1=(cos(nx*4.8+uTime*5.2*dir+1.2)*0.74+sin(nx*8.6-uTime*4.0)*0.26)*amp*maxY*0.96;
      float w0=(sin(nx*6.2-uTime*6.0)*0.68+sin(nx*10.6+uTime*4.3*dir)*0.32)*amp*maxY*0.88;
      if(uRibbons>=4) strand(acc,abs(pt.y-w3),0.0,0.54,1.95,c3,0.90*inX,uGlow,aa);
      if(uRibbons>=3) strand(acc,abs(pt.y-w2),0.0,0.56,1.90,c2,0.94*inX,uGlow,aa);
      strand(acc,abs(pt.y-w1),0.0,0.58,1.85,c1,0.96*inX,uGlow,aa);
      strand(acc,abs(pt.y-w0),0.0,0.60,1.60,c0,0.98*inX,uGlow,aa);
      res.rgb=clamp(res.rgb+(acc/(1.0+acc*0.46))*sh,vec3(0.0),vec3(res.a));
      vec2 n=rnorm(pt,hs,r);
      comp(res,mix(vec3(0.96,0.97,1.0),mix(c1,c2,0.5+0.5*nx),0.14),(0.045+0.46*pow(clamp(-n.y,0.0,1.0),1.8)+0.025*clamp(n.y,0.0,1.0))*cov(abs(d+0.28)-0.28,eaa));
      fragColor=res;
    }`;
  if (gl) {
    const mk=(t,s)=>{const o=gl.createShader(t);gl.shaderSource(o,s);gl.compileShader(o);return o;};
    const prog=gl.createProgram();
    gl.attachShader(prog,mk(gl.VERTEX_SHADER,VS));
    gl.attachShader(prog,mk(gl.FRAGMENT_SHADER,FS));
    gl.linkProgram(prog); gl.useProgram(prog);
    gl.bindVertexArray(gl.createVertexArray());
    const loc={}; ['uRes','uDpr','uWidth','uTime','uChroma','uGlow','uRibbons','uMotion','uC0','uC1','uC2','uC3'].forEach(k=>loc[k]=gl.getUniformLocation(prog,k));
    const t0=performance.now();
    function draw(now){
      const dpr=Math.min(window.devicePixelRatio||1,2);
      const cw=Math.round(420*dpr), ch=Math.round(128*dpr);
      if(canvas.width!==cw||canvas.height!==ch){canvas.width=cw;canvas.height=ch;}
      const meta=STATE_META.find(s=>s.key===selected)||STATE_META[0];
      const hexes=theme.states[selected]||['#F8FAFC','#22D3EE','#34D399','#A78BFA'];
      gl.viewport(0,0,cw,ch); gl.clearColor(0,0,0,0); gl.clear(gl.COLOR_BUFFER_BIT);
      gl.uniform2f(loc.uRes,cw,ch); gl.uniform1f(loc.uDpr,dpr); gl.uniform1f(loc.uWidth,meta.width);
      gl.uniform1f(loc.uTime,(now-t0)/1000); gl.uniform1f(loc.uChroma,theme.chroma);
      gl.uniform1f(loc.uGlow,theme.glow); gl.uniform1i(loc.uRibbons,theme.ribbon_count);
      gl.uniform1i(loc.uMotion,meta.motion);
      gl.uniform3fv(loc.uC0,hexToRgb(hexes[0])); gl.uniform3fv(loc.uC1,hexToRgb(hexes[1]));
      gl.uniform3fv(loc.uC2,hexToRgb(hexes[2])); gl.uniform3fv(loc.uC3,hexToRgb(hexes[3]));
      gl.drawArrays(gl.TRIANGLES,0,3);
      requestAnimationFrame(draw);
    }
    requestAnimationFrame(draw);
  }
})();
</script>
</body>
</html>
"""


def run_color_picker(
    open_browser: bool = True,
    port: int = 0,
    auto_close_on_tab_exit: bool = False,
) -> None:
    """Launch ephemeral localhost HTML color customizer (Ctrl+C to exit).

    When ``auto_close_on_tab_exit`` is True (used when launched windowlessly from
    the Start Menu or System Tray), closing the browser tab triggers a 2.5-second
    graceful shutdown timer (cancelled if the page reloads) so the server leaves
    0 MB RAM behind.
    """
    html_bytes = _build_html().encode("utf-8")
    shutdown_lock = threading.Lock()
    shutdown_timer: list[Optional[threading.Timer]] = [None]
    server_ref: list[Optional[ThreadingHTTPServer]] = [None]

    def _cancel_shutdown() -> None:
        with shutdown_lock:
            if shutdown_timer[0] is not None:
                shutdown_timer[0].cancel()
                shutdown_timer[0] = None

    def _schedule_shutdown(delay: float = 2.5) -> None:
        if not auto_close_on_tab_exit:
            return
        with shutdown_lock:
            if shutdown_timer[0] is not None:
                shutdown_timer[0].cancel()

            def _do_stop() -> None:
                srv = server_ref[0]
                if srv is not None:
                    srv.shutdown()

            t = threading.Timer(delay, _do_stop)
            t.daemon = True
            t.start()
            shutdown_timer[0] = t

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            return

        def _send_json(self, data: dict, status: int = 200) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            _cancel_shutdown()
            if self.path in ("/", "/index.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
            elif self.path == "/api/theme":
                self._send_json(load_theme())
            else:
                self.send_error(404)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except Exception:
                body = {}

            if self.path == "/api/bye":
                self._send_json({"ok": True})
                _schedule_shutdown(2.5)
                return

            _cancel_shutdown()
            if self.path == "/api/save":
                path = save_theme(body)
                self._send_json({"ok": True, "path": str(path)})
            elif self.path == "/api/preview":
                theme_payload = body.get("theme") or {}
                state_name = body.get("state")
                notify_running_pill({"cmd": "preview_theme", "theme": theme_payload})
                if state_name:
                    notify_running_pill({"cmd": "state", "state": state_name, "level": 0.65, "progress": 0.4})
                self._send_json({"ok": True})
            elif self.path == "/api/reset":
                THEME_FILE.unlink(missing_ok=True)
                fresh = load_theme()
                notify_running_pill({"cmd": "reload_theme"})
                self._send_json(fresh)
            else:
                self.send_error(404)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server_ref[0] = server
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"
    log_info(f"Pill color customizer running at {url} (Ctrl+C to close)")
    print(f"LocalFlow Pill Color Picker: {url}")
    print(f"Theme file: {THEME_FILE}")
    print("Press Ctrl+C when finished.")

    if open_browser:
        threading.Timer(0.25, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        _cancel_shutdown()
        server.server_close()
