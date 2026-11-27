// WebGL2 renderer for Layout2D: one instanced quad per rectangle, one draw call per visible layer.

const VS = `#version 300 es
in vec2 a_corner;            // unit quad corner (0..1)
in vec4 a_rect;              // x0 y0 x1 y1 in microns, per instance
uniform vec2 u_scale;        // microns -> clip
uniform vec2 u_offset;
void main() {
  vec2 p = mix(a_rect.xy, a_rect.zw, a_corner);
  gl_Position = vec4(p * u_scale + u_offset, 0.0, 1.0);
}`;
const FS = `#version 300 es
precision mediump float;
uniform vec4 u_color;
out vec4 o;
void main() { o = u_color; }`;

const VS_C = `#version 300 es
in vec2 a_corner; in vec4 a_rect; in vec4 a_color;
uniform vec2 u_scale; uniform vec2 u_offset;
out vec4 v_color;
void main() {
  vec2 p = mix(a_rect.xy, a_rect.zw, a_corner);
  gl_Position = vec4(p * u_scale + u_offset, 0.0, 1.0);
  v_color = a_color;
}`;
const FS_C = `#version 300 es
precision mediump float;
in vec4 v_color; out vec4 o;
void main() { o = v_color; }`;

function compile(gl: WebGL2RenderingContext, type: number, src: string) {
  const s = gl.createShader(type)!;
  gl.shaderSource(s, src);
  gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) ?? "shader");
  return s;
}

export interface View { cx: number; cy: number; umPerPx: number }
export interface DrawLayer { offset: number; count: number; color: [number, number, number, number] }

export class LayoutRenderer {
  private gl: WebGL2RenderingContext;
  private prog: WebGLProgram;
  private vao: WebGLVertexArrayObject;
  private rectBuf: WebGLBuffer;
  private overlayBuf: WebGLBuffer;
  private overlayCount = 0;
  private loc: { rect: number; scale: WebGLUniformLocation; offset: WebGLUniformLocation; color: WebGLUniformLocation };
  private cprog: WebGLProgram;
  private cvao: WebGLVertexArrayObject;
  private cRect: WebGLBuffer;
  private cColor: WebGLBuffer;
  private cCount = 0;
  private cloc: { rect: number; color: number; scale: WebGLUniformLocation; offset: WebGLUniformLocation };

  constructor(private canvas: HTMLCanvasElement) {
    const gl = canvas.getContext("webgl2", { antialias: false, alpha: false });
    if (!gl) throw new Error("WebGL2 is not available in this browser");
    this.gl = gl;
    const p = gl.createProgram()!;
    gl.attachShader(p, compile(gl, gl.VERTEX_SHADER, VS));
    gl.attachShader(p, compile(gl, gl.FRAGMENT_SHADER, FS));
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) ?? "link");
    this.prog = p;
    this.vao = gl.createVertexArray()!;
    gl.bindVertexArray(this.vao);
    const quad = gl.createBuffer()!;
    gl.bindBuffer(gl.ARRAY_BUFFER, quad);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
    const corner = gl.getAttribLocation(p, "a_corner");
    gl.enableVertexAttribArray(corner);
    gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);
    this.loc = {
      rect: gl.getAttribLocation(p, "a_rect"),
      scale: gl.getUniformLocation(p, "u_scale")!,
      offset: gl.getUniformLocation(p, "u_offset")!,
      color: gl.getUniformLocation(p, "u_color")!,
    };
    gl.enableVertexAttribArray(this.loc.rect);
    gl.vertexAttribDivisor(this.loc.rect, 1);
    this.rectBuf = gl.createBuffer()!;
    this.overlayBuf = gl.createBuffer()!;

    // Second program: per-rectangle colours (heatmaps).
    const cp = gl.createProgram()!;
    gl.attachShader(cp, compile(gl, gl.VERTEX_SHADER, VS_C));
    gl.attachShader(cp, compile(gl, gl.FRAGMENT_SHADER, FS_C));
    gl.linkProgram(cp);
    this.cprog = cp;
    this.cvao = gl.createVertexArray()!;
    gl.bindVertexArray(this.cvao);
    gl.bindBuffer(gl.ARRAY_BUFFER, quad);
    const cc = gl.getAttribLocation(cp, "a_corner");
    gl.enableVertexAttribArray(cc);
    gl.vertexAttribPointer(cc, 2, gl.FLOAT, false, 0, 0);
    this.cloc = { rect: gl.getAttribLocation(cp, "a_rect"), color: gl.getAttribLocation(cp, "a_color"),
                  scale: gl.getUniformLocation(cp, "u_scale")!, offset: gl.getUniformLocation(cp, "u_offset")! };
    this.cRect = gl.createBuffer()!;
    this.cColor = gl.createBuffer()!;
    gl.bindBuffer(gl.ARRAY_BUFFER, this.cRect);
    gl.enableVertexAttribArray(this.cloc.rect);
    gl.vertexAttribPointer(this.cloc.rect, 4, gl.FLOAT, false, 0, 0);
    gl.vertexAttribDivisor(this.cloc.rect, 1);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.cColor);
    gl.enableVertexAttribArray(this.cloc.color);
    gl.vertexAttribPointer(this.cloc.color, 4, gl.FLOAT, false, 0, 0);
    gl.vertexAttribDivisor(this.cloc.color, 1);
    gl.bindVertexArray(this.vao);
  }

  /** Coloured rectangles drawn over the layout (heatmap bins, slack-coloured cells). */
  setColored(rects: Float32Array, colors: Float32Array) {
    const gl = this.gl;
    gl.bindBuffer(gl.ARRAY_BUFFER, this.cRect);
    gl.bufferData(gl.ARRAY_BUFFER, rects, gl.DYNAMIC_DRAW);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.cColor);
    gl.bufferData(gl.ARRAY_BUFFER, colors, gl.DYNAMIC_DRAW);
    this.cCount = rects.length / 4;
  }

  setRects(rects: Float32Array) {
    const gl = this.gl;
    gl.bindBuffer(gl.ARRAY_BUFFER, this.rectBuf);
    gl.bufferData(gl.ARRAY_BUFFER, rects, gl.STATIC_DRAW);
  }

  setOverlay(rects: Float32Array) {
    const gl = this.gl;
    gl.bindBuffer(gl.ARRAY_BUFFER, this.overlayBuf);
    gl.bufferData(gl.ARRAY_BUFFER, rects, gl.DYNAMIC_DRAW);
    this.overlayCount = rects.length / 4;
  }

  draw(view: View, layers: DrawLayer[], overlayColor: [number, number, number, number], cells?: DrawLayer & { buf: WebGLBuffer }) {
    const gl = this.gl, c = this.canvas;
    gl.viewport(0, 0, c.width, c.height);
    gl.clearColor(0.03, 0.04, 0.06, 1);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    gl.useProgram(this.prog);
    gl.bindVertexArray(this.vao);
    const sx = 2 / (c.width * view.umPerPx), sy = 2 / (c.height * view.umPerPx);
    gl.uniform2f(this.loc.scale, sx, sy);
    gl.uniform2f(this.loc.offset, -view.cx * sx, -view.cy * sy);
    const pass = (buf: WebGLBuffer, offset: number, count: number, color: [number, number, number, number]) => {
      if (!count) return;
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.vertexAttribPointer(this.loc.rect, 4, gl.FLOAT, false, 16, offset * 16);
      gl.uniform4fv(this.loc.color, color);
      gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, count);
    };
    for (const l of layers) pass(this.rectBuf, l.offset, l.count, l.color);
    if (cells) pass(cells.buf, 0, cells.count, cells.color);
    if (this.cCount) {
      gl.useProgram(this.cprog);
      gl.bindVertexArray(this.cvao);
      gl.uniform2f(this.cloc.scale, sx, sy);
      gl.uniform2f(this.cloc.offset, -view.cx * sx, -view.cy * sy);
      gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, this.cCount);
      gl.useProgram(this.prog);
      gl.bindVertexArray(this.vao);
    }
    pass(this.overlayBuf, 0, this.overlayCount, overlayColor);
  }

  makeBuffer(rects: Float32Array): WebGLBuffer {
    const gl = this.gl, b = gl.createBuffer()!;
    gl.bindBuffer(gl.ARRAY_BUFFER, b);
    gl.bufferData(gl.ARRAY_BUFFER, rects, gl.STATIC_DRAW);
    return b;
  }
}

export function hexToRgba(hex: string, a: number): [number, number, number, number] {
  const n = parseInt(hex.replace("#", ""), 16);
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255, a];
}

/** Outline rectangles (4 thin rects each) of a given pixel width. */
export function outlines(boxes: [number, number, number, number][], w: number): Float32Array {
  const out = new Float32Array(boxes.length * 16);
  boxes.forEach(([x0, y0, x1, y1], i) => {
    out.set([x0, y0, x1, y0 + w, x0, y1 - w, x1, y1, x0, y0, x0 + w, y1, x1 - w, y0, x1, y1], i * 16);
  });
  return out;
}

export function segmentRects(segs: [string, number, number, number, number][], w: number): Float32Array {
  const out = new Float32Array(segs.length * 4);
  segs.forEach(([, x1, y1, x2, y2], i) => {
    out.set([Math.min(x1, x2) - w, Math.min(y1, y2) - w, Math.max(x1, x2) + w, Math.max(y1, y2) + w], i * 4);
  });
  return out;
}

export function distToSegment(px: number, py: number, x1: number, y1: number, x2: number, y2: number) {
  const dx = x2 - x1, dy = y2 - y1, L = dx * dx + dy * dy;
  const t = L === 0 ? 0 : Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / L));
  return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
}

/** Perceptually ordered colour ramp (dark blue -> teal -> yellow -> red), t in [0, 1]. */
export function ramp(t: number): [number, number, number] {
  const stops: [number, number, number][] = [[0.07, 0.1, 0.4], [0.0, 0.55, 0.6], [0.95, 0.85, 0.2], [0.85, 0.15, 0.1]];
  const x = Math.max(0, Math.min(1, t)) * (stops.length - 1), i = Math.min(Math.floor(x), stops.length - 2), f = x - i;
  return [0, 1, 2].map((k) => stops[i][k] + (stops[i + 1][k] - stops[i][k]) * f) as [number, number, number];
}
