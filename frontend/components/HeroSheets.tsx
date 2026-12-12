"use client";

import { useEffect, useRef } from "react";

// Rippling fabric sheets behind the logo, drawn with plain WebGL.

const GRID = 56;

// Top to bottom: colour, ribbed texture amount
const SHEETS: [number, number, number, number][] = [
  [0.84, 0.85, 0.88, 0],
  [0.95, 0.95, 0.96, 0],
  [0.2, 0.2, 0.22, 0],
  [0.87, 0.94, 0.16, 0],
  [0.92, 0.92, 0.94, 0],
  [0.22, 0.22, 0.24, 0],
  [1.0, 0.5, 0.15, 1],
  [0.88, 0.87, 0.9, 0],
];

const VERTEX = `
precision mediump float;
attribute vec2 p;
uniform float time, layer, aspect;
uniform vec2 pointer;
varying vec3 vNormal;
varying vec2 vUv;

float height(vec2 q) {
  float t = time * 0.7 - layer * 0.16;
  float edge = dot(q, q);
  return sin(q.x * 2.5 + t) * 0.13
       + sin(q.y * 3.1 - t * 0.8 + 1.3) * 0.11
       + sin((q.x + q.y) * 3.7 + t * 0.6) * 0.05
       + edge * (0.13 - layer * 0.012);
}

vec3 turn(vec3 v) {
  float a = 0.74 + pointer.x * 0.14 + sin(time * 0.25) * 0.05;
  v = vec3(cos(a) * v.x + sin(a) * v.z, v.y, -sin(a) * v.x + cos(a) * v.z);
  float b = 0.5 + pointer.y * 0.08;
  return vec3(v.x, cos(b) * v.y - sin(b) * v.z, sin(b) * v.y + cos(b) * v.z);
}

void main() {
  vUv = p;
  float h = height(p);
  float e = 0.02;
  vNormal = turn(normalize(vec3(h - height(p + vec2(e, 0.0)), e, h - height(p + vec2(0.0, e)))));
  float scale = 1.0 - layer * 0.012;
  vec3 v = turn(vec3(p.x * scale, h + 0.28 - layer * 0.125, p.y * scale));
  float z = v.z - 4.6;
  float f = 3.15;
  gl_Position = vec4(v.x * f / aspect, v.y * f, (-z - 4.6) * 0.3 * -z, -z);
}`;

const FRAGMENT = `
precision mediump float;
uniform vec4 colour;
uniform float layer, time;
varying vec3 vNormal;
varying vec2 vUv;

void main() {
  vec3 n = normalize(vNormal);
  if (!gl_FrontFacing) n = -n;
  vec3 light = normalize(vec3(-0.45, 0.8, 0.55));
  float diffuse = max(dot(n, light), 0.0);
  float shine = pow(max(dot(n, normalize(light + vec3(0.0, 0.0, 1.0))), 0.0), 26.0);
  vec3 c = colour.rgb * (0.42 + diffuse * 0.68);
  c += vec3(0.03, 0.02, 0.07) * (1.0 - diffuse);
  c *= 1.0 - colour.a * 0.12 * step(0.0, sin(vUv.x * 190.0));
  c += shine * 0.22;
  // Contact shadow from the logo on the top sheet
  if (layer < 0.5) c *= 1.0 - 0.34 * smoothstep(0.62, 0.05, length(vUv - vec2(0.05, 0.12)));
  // Pale cut edge
  float rim = max(abs(vUv.x), abs(vUv.y));
  c = mix(c, vec3(0.97), smoothstep(0.985, 0.998, rim) * 0.7);
  gl_FragColor = vec4(c, 1.0);
}`;

function compile(gl: WebGLRenderingContext, type: number, source: string) {
  const shader = gl.createShader(type)!;
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  return shader;
}

export default function HeroSheets({ moving }: { moving: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const movingRef = useRef(moving);
  const wakeRef = useRef<() => void>(() => {});

  useEffect(() => {
    movingRef.current = moving;
    wakeRef.current();
  }, [moving]);

  useEffect(() => {
    const canvas = canvasRef.current;
    // Without WebGL the logo simply stands alone
    const gl = canvas?.getContext("webgl", { antialias: true, alpha: true });
    if (!canvas || !gl) return;

    const program = gl.createProgram()!;
    gl.attachShader(program, compile(gl, gl.VERTEX_SHADER, VERTEX));
    gl.attachShader(program, compile(gl, gl.FRAGMENT_SHADER, FRAGMENT));
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      console.error("Hero shader failed:", gl.getProgramInfoLog(program));
      return;
    }
    gl.useProgram(program);

    const points: number[] = [];
    const indices: number[] = [];
    for (let y = 0; y <= GRID; y++) {
      for (let x = 0; x <= GRID; x++) {
        points.push((x / GRID) * 2 - 1, (y / GRID) * 2 - 1);
        if (x < GRID && y < GRID) {
          const i = y * (GRID + 1) + x;
          indices.push(i, i + GRID + 1, i + 1, i + 1, i + GRID + 1, i + GRID + 2);
        }
      }
    }
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(points), gl.STATIC_DRAW);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(indices), gl.STATIC_DRAW);
    const position = gl.getAttribLocation(program, "p");
    gl.enableVertexAttribArray(position);
    gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
    gl.enable(gl.DEPTH_TEST);

    const uniform = (name: string) => gl.getUniformLocation(program, name);
    const u = {
      time: uniform("time"),
      layer: uniform("layer"),
      aspect: uniform("aspect"),
      pointer: uniform("pointer"),
      colour: uniform("colour"),
    };

    let frame = 0;
    let last = 0;
    let time = 2;
    let visible = true;
    const pointer = { x: 0, y: 0, toX: 0, toY: 0 };

    const draw = () => {
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.uniform1f(u.time, time);
      gl.uniform1f(u.aspect, canvas.width / canvas.height);
      gl.uniform2f(u.pointer, pointer.x, pointer.y);
      SHEETS.forEach((colour, layer) => {
        gl.uniform1f(u.layer, layer);
        gl.uniform4f(u.colour, ...colour);
        gl.drawElements(gl.TRIANGLES, indices.length, gl.UNSIGNED_SHORT, 0);
      });
    };

    const loop = (now: number) => {
      time += Math.min((now - last) / 1000, 0.05);
      last = now;
      pointer.x += (pointer.toX - pointer.x) * 0.05;
      pointer.y += (pointer.toY - pointer.y) * 0.05;
      draw();
      frame = movingRef.current && visible ? requestAnimationFrame(loop) : 0;
    };
    const wake = () => {
      if (frame || !movingRef.current || !visible) return;
      last = performance.now();
      frame = requestAnimationFrame(loop);
    };
    wakeRef.current = wake;

    const resize = new ResizeObserver(() => {
      const ratio = Math.min(window.devicePixelRatio, 2);
      canvas.width = canvas.clientWidth * ratio;
      canvas.height = canvas.clientHeight * ratio;
      draw();
    });
    resize.observe(canvas);

    const seen = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      wake();
    });
    seen.observe(canvas);

    const onPointer = (event: PointerEvent) => {
      pointer.toX = (event.clientX / window.innerWidth) * 2 - 1;
      pointer.toY = (event.clientY / window.innerHeight) * 2 - 1;
    };
    window.addEventListener("pointermove", onPointer, { passive: true });

    wake();
    return () => {
      cancelAnimationFrame(frame);
      wakeRef.current = () => {};
      resize.disconnect();
      seen.disconnect();
      window.removeEventListener("pointermove", onPointer);
    };
  }, []);

  return <canvas ref={canvasRef} />;
}
