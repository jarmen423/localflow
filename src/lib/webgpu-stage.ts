/**
 * LocalFlow Homepage — Real 4-Pass HDR WebGPU Renderer (`navigator.gpu` + `.wgsl`)
 *
 * Pipeline (zero libraries, one device, four passes per frame):
 *   1. acoustic.wgsl -> scene (rgba16float, full canvas)    Studio lattice + 4-ribbon field + Liquid Glass SDF pill
 *   2. blur.wgsl     -> glowA (rgba16float, quarter size)   Horizontal 9-tap Gaussian threshold bloom
 *   3. blur.wgsl     -> glowB (rgba16float, quarter size)   Vertical 9-tap Gaussian bloom
 *   4. post.wgsl     -> swapchain canvas                    Phosphor halation + vignette + filmic shoulder + 12fps micro-grain
 */

import type { StageFrameState, StageRenderer } from "./pill-chords";

const VERTEX_WGSL = /* wgsl */ `
struct VSOut {
  @builtin(position) pos: vec4f,
  @location(0) uv: vec2f,
}
@vertex fn vs_main(@builtin(vertex_index) i: u32) -> VSOut {
  let p = vec2f(f32((i << 1u) & 2u), f32(i & 2u));
  var o: VSOut;
  o.pos = vec4f(p * 2.0 - 1.0, 0.0, 1.0);
  o.uv = vec2f(p.x, 1.0 - p.y);
  return o;
}
`;

const SCENE_FORMAT = "rgba16float";
const MAX_PIXELS = 3.2e6;

// Minimal inline WebGPU types so we don't need extra @webgpu/types devDeps
interface GPUAdapterLike {
  requestDevice(): Promise<GPUDeviceLike>;
}
interface GPUDeviceLike {
  lost: Promise<{ message: string }>;
  queue: {
    writeBuffer(buf: unknown, offset: number, data: BufferSource): void;
    submit(cmds: unknown[]): void;
  };
  createShaderModule(desc: { label: string; code: string }): {
    getCompilationInfo(): Promise<{ messages: Array<{ type: string; lineNum: number; linePos: number; message: string }> }>;
  };
  createRenderPipelineAsync(desc: unknown): Promise<{ getBindGroupLayout(i: number): unknown }>;
  createBuffer(desc: { size: number; usage: number }): { destroy(): void };
  createSampler(desc: unknown): unknown;
  createTexture(desc: unknown): { createView(): unknown; destroy(): void };
  createBindGroup(desc: unknown): unknown;
  createCommandEncoder(): {
    beginRenderPass(desc: unknown): {
      setPipeline(p: unknown): void;
      setBindGroup(i: number, b: unknown): void;
      draw(n: number): void;
      end(): void;
    };
    finish(): unknown;
  };
  destroy(): void;
}
interface GPUContextLike {
  configure(desc: unknown): void;
  getCurrentTexture(): { createView(): unknown };
}
interface NavigatorGPU {
  requestAdapter(opts?: { powerPreference?: string }): Promise<GPUAdapterLike | null>;
  getPreferredCanvasFormat(): string;
}

const GPU_BUFFER_USAGE_UNIFORM = 0x0040;
const GPU_BUFFER_USAGE_COPY_DST = 0x0008;
const GPU_TEX_USAGE_RENDER_ATTACHMENT = 0x0010;
const GPU_TEX_USAGE_TEXTURE_BINDING = 0x0004;

export async function createWebGPUStage(
  canvas: HTMLCanvasElement,
  opts: { basePath?: string; onLost?: (reason: string) => void } = {}
): Promise<StageRenderer | null> {
  if (typeof navigator === "undefined" || !("gpu" in navigator)) return null;
  const gpu = (navigator as unknown as { gpu?: NavigatorGPU }).gpu;
  if (!gpu) return null;

  let adapter: GPUAdapterLike | null = null;
  try {
    adapter = await gpu.requestAdapter();
  } catch {
    return null;
  }
  if (!adapter) return null;

  let device: GPUDeviceLike;
  try {
    device = await adapter.requestDevice();
  } catch {
    return null;
  }

  const rawContext = canvas.getContext("webgpu") as unknown as GPUContextLike | null;
  if (!rawContext) {
    device.destroy();
    return null;
  }
  const context: GPUContextLike = rawContext;

  const canvasFormat = gpu.getPreferredCanvasFormat();
  context.configure({ device, format: canvasFormat, alphaMode: "opaque" });

  const base = opts.basePath ?? "/shaders/";
  const [acousticSrc, blurSrc, postSrc] = await Promise.all(
    ["acoustic", "blur", "post"].map(async (name) => {
      const res = await fetch(`${base}${name}.wgsl`);
      if (!res.ok) throw new Error(`${name}.wgsl: HTTP ${res.status}`);
      return res.text();
    })
  );

  async function buildPipeline(label: string, fragmentCode: string, format: string) {
    const shaderModule = device.createShaderModule({ label, code: VERTEX_WGSL + fragmentCode });
    const info = await shaderModule.getCompilationInfo();
    const errs = info.messages.filter((m) => m.type === "error");
    if (errs.length > 0) {
      throw new Error(
        `${label}.wgsl compile error: ${errs.map((e) => `${e.lineNum}:${e.linePos} ${e.message}`).join("; ")}`
      );
    }
    return device.createRenderPipelineAsync({
      label,
      layout: "auto",
      vertex: { module: shaderModule, entryPoint: "vs_main" },
      fragment: { module: shaderModule, entryPoint: "fs_main", targets: [{ format }] },
      primitive: { topology: "triangle-list" },
    });
  }

  const [acousticPipe, blurPipe, postPipe] = await Promise.all([
    buildPipeline("acoustic", acousticSrc, SCENE_FORMAT),
    buildPipeline("blur", blurSrc, SCENE_FORMAT),
    buildPipeline("post", postSrc, canvasFormat),
  ]);

  const makeUniform = (floats: number) =>
    device.createBuffer({
      size: floats * 4,
      usage: GPU_BUFFER_USAGE_UNIFORM | GPU_BUFFER_USAGE_COPY_DST,
    });

  const acousticBuf = makeUniform(40);
  const acousticData = new Float32Array(40);
  const blurABuf = makeUniform(8);
  const blurAData = new Float32Array(8);
  const blurBBuf = makeUniform(8);
  const blurBData = new Float32Array(8);
  const postBuf = makeUniform(8);
  const postData = new Float32Array(8);

  const sampler = device.createSampler({
    magFilter: "linear",
    minFilter: "linear",
    addressModeU: "clamp-to-edge",
    addressModeV: "clamp-to-edge",
  });

  let width = 0;
  let height = 0;
  let currentScale = 1;
  let destroyed = false;

  let sceneTex: { createView(): unknown; destroy(): void } | null = null;
  let glowATex: { createView(): unknown; destroy(): void } | null = null;
  let glowBTex: { createView(): unknown; destroy(): void } | null = null;

  let acousticBind: unknown = null;
  let blurABind: unknown = null;
  let blurBBind: unknown = null;
  let postBind: unknown = null;

  device.lost.then((info) => {
    if (!destroyed) {
      opts.onLost?.(info?.message || "WebGPU device lost");
    }
  });

  const makeTex = (w: number, h: number) =>
    device.createTexture({
      size: [w, h],
      format: SCENE_FORMAT,
      usage: GPU_TEX_USAGE_RENDER_ATTACHMENT | GPU_TEX_USAGE_TEXTURE_BINDING,
    });

  function allocate() {
    sceneTex?.destroy();
    glowATex?.destroy();
    glowBTex?.destroy();

    const qw = Math.max(1, width >> 2);
    const qh = Math.max(1, height >> 2);
    sceneTex = makeTex(width, height);
    glowATex = makeTex(qw, qh);
    glowBTex = makeTex(qw, qh);

    const bind = (pipe: { getBindGroupLayout(i: number): unknown }, resources: unknown[]) =>
      device.createBindGroup({
        layout: pipe.getBindGroupLayout(0),
        entries: resources.map((resource, binding) => ({ binding, resource })),
      });

    acousticBind = bind(acousticPipe, [{ buffer: acousticBuf }]);
    blurABind = bind(blurPipe, [{ buffer: blurABuf }, sceneTex.createView(), sampler]);
    blurBBind = bind(blurPipe, [{ buffer: blurBBuf }, glowATex.createView(), sampler]);
    postBind = bind(postPipe, [{ buffer: postBuf }, sceneTex.createView(), glowBTex.createView(), sampler]);

    // Horizontal pass extracts HDR optical cores > 0.72 for subtle phosphor bloom
    blurAData.set([1, 0, 1 / width, 1 / height, 0.72, 3.4, 0, 0]);
    // Vertical pass softens across quarter-res target
    blurBData.set([0, 1, 1 / qw, 1 / qh, -1.0, 1.5, 0, 0]);
    device.queue.writeBuffer(blurABuf, 0, blurAData);
    device.queue.writeBuffer(blurBBuf, 0, blurBData);
  }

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
    allocate();
  }

  function runPass(
    encoder: ReturnType<GPUDeviceLike["createCommandEncoder"]>,
    view: unknown,
    pipe: unknown,
    bindGroup: unknown
  ) {
    const p = encoder.beginRenderPass({
      colorAttachments: [
        {
          view,
          loadOp: "clear",
          storeOp: "store",
          clearValue: { r: 0.025, g: 0.028, b: 0.036, a: 1 },
        },
      ],
    });
    p.setPipeline(pipe);
    p.setBindGroup(0, bindGroup);
    p.draw(3);
    p.end();
  }

  function render(s: StageFrameState) {
    if (destroyed || !sceneTex || !glowATex || !glowBTex || width <= 0 || height <= 0) return;
    const sc = currentScale;

    // Pack 40 floats (10 vec4f) matching acoustic.wgsl AcousticParams
    acousticData[0] = width;
    acousticData[1] = height;
    acousticData[2] = sc;
    acousticData[3] = s.time;

    acousticData[4] = s.pillCx * sc;
    acousticData[5] = s.pillCy * sc;
    acousticData[6] = s.pillScale;
    acousticData[7] = s.pillAlpha;

    acousticData[8] = s.widthPt;
    acousticData[9] = s.heightPt;
    acousticData[10] = s.hoverT;
    acousticData[11] = s.progress;

    acousticData[12] = s.motionCode;
    acousticData[13] = s.level;
    acousticData[14] = s.isPaused ? 1 : 0;
    acousticData[15] = s.hoverZone;

    acousticData[16] = s.cursorX * sc;
    acousticData[17] = s.cursorY * sc;
    acousticData[18] = s.cursorStrength;
    acousticData[19] = s.scrollProgress;

    acousticData[20] = s.ambientAlpha;
    acousticData[21] = s.fieldY * sc;
    acousticData[22] = s.scrubPreview;
    acousticData[23] = s.bootProgress;

    acousticData[24] = s.c0[0];
    acousticData[25] = s.c0[1];
    acousticData[26] = s.c0[2];
    acousticData[27] = s.chroma;

    acousticData[28] = s.c1[0];
    acousticData[29] = s.c1[1];
    acousticData[30] = s.c1[2];
    acousticData[31] = s.glow;

    acousticData[32] = s.c2[0];
    acousticData[33] = s.c2[1];
    acousticData[34] = s.c2[2];
    acousticData[35] = 0;

    acousticData[36] = s.c3[0];
    acousticData[37] = s.c3[1];
    acousticData[38] = s.c3[2];
    acousticData[39] = 0;

    device.queue.writeBuffer(acousticBuf, 0, acousticData);

    postData[0] = width;
    postData[1] = height;
    postData[2] = s.time;
    postData[3] = s.halation;
    postData[4] = s.grain;
    postData[5] = s.vignette;
    postData[6] = 0;
    postData[7] = 0;
    device.queue.writeBuffer(postBuf, 0, postData);

    let targetView: unknown;
    try {
      targetView = context.getCurrentTexture().createView();
    } catch {
      return;
    }

    const encoder = device.createCommandEncoder();
    runPass(encoder, sceneTex.createView(), acousticPipe, acousticBind);
    runPass(encoder, glowATex.createView(), blurPipe, blurABind);
    runPass(encoder, glowBTex.createView(), blurPipe, blurBBind);
    runPass(encoder, targetView, postPipe, postBind);
    device.queue.submit([encoder.finish()]);
  }

  function destroy() {
    if (destroyed) return;
    destroyed = true;
    sceneTex?.destroy();
    glowATex?.destroy();
    glowBTex?.destroy();
    acousticBuf.destroy();
    blurABuf.destroy();
    blurBBuf.destroy();
    postBuf.destroy();
    device.destroy();
  }

  return { backend: "webgpu", resize, render, destroy };
}
