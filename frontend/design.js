// Looks only: navigation, entrances, card outlines and the hero. The demo itself is in app.js.
(() => {
const root = document.documentElement;

// Navigation
const bar = document.getElementById("bar");
const menu = document.getElementById("menu");
const links = [...document.querySelectorAll("#links a")];
function setMenu(open) {
  bar.classList.toggle("open", open);
  menu.setAttribute("aria-expanded", String(open));
}
menu.addEventListener("click", () => setMenu(!bar.classList.contains("open")));
links.forEach((link) => link.addEventListener("click", () => setMenu(false)));
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || !bar.classList.contains("open")) return;
  setMenu(false);
  menu.focus();
});
function onScroll() {
  bar.classList.toggle("scrolled", window.scrollY > 50);
  // The last section is too short to reach the top, so the end of the page counts as it
  const atEnd = window.innerHeight + window.scrollY >= root.scrollHeight - 8;
  for (const link of links) {
    const box = document.querySelector(link.hash).getBoundingClientRect();
    if (atEnd ? link === links.at(-1) : box.top <= 140 && box.bottom > 140) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
}
window.addEventListener("scroll", onScroll, { passive: true });
onScroll();

// Section headings slide in once
const entrances = new IntersectionObserver((entries) => {
  for (const { isIntersecting, target } of entries) {
    if (!isIntersecting) continue;
    target.classList.remove("waiting");
    entrances.unobserve(target);
  }
}, { threshold: 0.3 });
for (const head of document.querySelectorAll(".head")) {
  head.classList.add("waiting");
  entrances.observe(head);
}

// Card outlines with the number in a cut-out corner
const SVG = "http://www.w3.org/2000/svg";
const R = 20, NW = 68, NH = 60, I = 0.5;
const outlines = new ResizeObserver((entries) => {
  for (const { target } of entries) {
    const w = target.offsetWidth, h = target.offsetHeight;
    target.querySelector(".outline path").setAttribute("d", `M${NW + R} ${I}H${w - R}A${R} ${R} 0 0 1 ${w - I} ${R}V${h - R}A${R} ${R} 0 0 1 ${w - R} ${h - I}H${R}A${R} ${R} 0 0 1 ${I} ${h - R}V${NH + R}A${R} ${R} 0 0 1 ${R} ${NH}H${NW - R}A${R} ${R} 0 0 0 ${NW} ${NH - R}V${R}A${R} ${R} 0 0 1 ${NW + R} ${I}Z`);
  }
});
for (const card of document.querySelectorAll(".cards li")) {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("class", "outline");
  svg.setAttribute("aria-hidden", "true");
  svg.append(document.createElementNS(SVG, "path"));
  card.prepend(svg);
  outlines.observe(card);
}

// Motion switch
let moving = true;
let wake = () => {};
const switches = document.querySelectorAll("[data-motion]");
function setMoving(on) {
  moving = on;
  root.classList.toggle("still", !on);
  switches.forEach((button) => button.setAttribute("aria-pressed", String((button.dataset.motion === "on") === on)));
  wake();
}
switches.forEach((button) => button.addEventListener("click", () => setMoving(button.dataset.motion === "on")));
if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) setMoving(false);

// Rippling sheets under the logo, drawn with plain WebGL. Without it the logo stands alone.
const canvas = document.getElementById("sheets");
const gl = canvas.getContext("webgl", { antialias: true, alpha: true });
if (!gl) return;

const GRID = 56;
// Top to bottom: colour, ribbed texture amount
const SHEETS = [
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

const program = gl.createProgram();
for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
  const shader = gl.createShader(type);
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  gl.attachShader(program, shader);
}
gl.linkProgram(program);
if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
  console.error("Hero shader failed:", gl.getProgramInfoLog(program));
  return;
}
gl.useProgram(program);

const points = [], indices = [];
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
const u = Object.fromEntries(["time", "layer", "aspect", "pointer", "colour"].map((name) => [name, gl.getUniformLocation(program, name)]));

let frame = 0, last = 0, time = 2, visible = true;
const pointer = { x: 0, y: 0, toX: 0, toY: 0 };

function draw() {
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
}
function loop(now) {
  time += Math.min((now - last) / 1000, 0.05);
  last = now;
  pointer.x += (pointer.toX - pointer.x) * 0.05;
  pointer.y += (pointer.toY - pointer.y) * 0.05;
  draw();
  frame = moving && visible ? requestAnimationFrame(loop) : 0;
}
wake = () => {
  if (frame || !moving || !visible) return;
  last = performance.now();
  frame = requestAnimationFrame(loop);
};
new ResizeObserver(() => {
  const ratio = Math.min(window.devicePixelRatio, 2);
  canvas.width = canvas.clientWidth * ratio;
  canvas.height = canvas.clientHeight * ratio;
  draw();
}).observe(canvas);
new IntersectionObserver(([entry]) => {
  visible = entry.isIntersecting;
  wake();
}).observe(canvas);
window.addEventListener("pointermove", (event) => {
  pointer.toX = (event.clientX / window.innerWidth) * 2 - 1;
  pointer.toY = (event.clientY / window.innerHeight) * 2 - 1;
}, { passive: true });
wake();
})();
