"use client";

import { useEffect, useRef, useState } from "react";
import { Mark } from "./icons";

/*
 * The hero picture: an isometric map of what Security Valley remembers. The padlock floats over
 * an orange memory core, cabled to six things it keeps, with packets flowing along the cables.
 * Plain inline SVG, so it paints with the first HTML: no images, no video, no WebGL.
 */

const W = 720;
const H = 470;
const S = 26; // pixels per grid unit
const OX = W / 2; // where grid point (0, 0, 0) lands
const OY = 248;
const C = Math.cos(Math.PI / 6);

type Point = [number, number];
const P = (x: number, y: number, z = 0): Point => [OX + (x - y) * C * S, OY + (x + y) * 0.5 * S - z * S];
const pts = (...list: Point[]) => list.map(([a, b]) => `${a.toFixed(1)},${b.toFixed(1)}`).join(" ");

// Lay flat artwork, drawn in grid units, onto a face: the top, the front-left side or the front-right side.
const onTop = (x: number, y: number, z: number) => { const [e, f] = P(x, y, z); return `matrix(${C * S} ${S / 2} ${-C * S} ${S / 2} ${e} ${f})`; };
const onLeft = (x: number, y: number, z: number) => { const [e, f] = P(x, y, z); return `matrix(${C * S} ${S / 2} 0 ${S} ${e} ${f})`; };

const TONES = {
  dark: ["#2f2f33", "#1e1e21", "#141416"],
  orange: ["#ff8a1f", "#e2700f", "#b9560a"],
  paper: ["#fbf9f6", "#ddd6cb", "#c7bfb3"],
} as const;

/** A box standing on the grid, centred on (cx, cy). */
function Block({ cx, cy, w, d, h, z = 0, tone = "dark", edge = false }: { cx: number; cy: number; w: number; d: number; h: number; z?: number; tone?: keyof typeof TONES; edge?: boolean }) {
  const [top, left, right] = TONES[tone];
  const x = cx - w / 2, y = cy - d / 2, x2 = x + w, y2 = y + d, zt = z + h;
  return (
    <g strokeWidth=".6" strokeLinejoin="round">
      <polygon fill={left} stroke={left} points={pts(P(x, y2, zt), P(x2, y2, zt), P(x2, y2, z), P(x, y2, z))} />
      <polygon fill={right} stroke={right} points={pts(P(x2, y, zt), P(x2, y2, zt), P(x2, y2, z), P(x2, y, z))} />
      <polygon fill={top} stroke={top} points={pts(P(x, y, zt), P(x2, y, zt), P(x2, y2, zt), P(x, y2, zt))} />
      {edge && <polyline className="edge" points={pts(P(x, y2, z), P(x2, y2, z), P(x2, y, z))} />}
    </g>
  );
}

type Node = { id: string; label: string; text: string; at: Point; out?: boolean };

const NODES: Node[] = [
  { id: "assets", label: "ASSETS", text: "Every site and API you test keeps its own memory", at: [-7, -1] },
  { id: "findings", label: "FINDINGS", text: "Confirmed bugs, each with a proof that replays", at: [-1, -7] },
  { id: "retests", label: "RETESTS", text: "Old proofs run again, so a regression is caught", at: [6, -6], out: true },
  { id: "decisions", label: "DECISIONS", text: "Accepted risks and corrections hold next time", at: [7, 1] },
  { id: "agent", label: "YOUR AGENT", text: "Claude Code, Cursor or any MCP client reads it first", at: [1, 7], out: true },
  { id: "deadends", label: "DEAD ENDS", text: "What failed, and why, so it is not tried again", at: [-6, 6] },
];

/** The cable from the core to a node, along the grid, reaching each node from the side away from its label. */
function cable([nx, ny]: Point, out = false) {
  const route: Point[] = [P(0, 0), P(0, ny), P(nx, ny)];
  if (!out) route.reverse();
  return "M" + route.map(([a, b]) => `${a.toFixed(1)} ${b.toFixed(1)}`).join("L");
}

/** What stands on each node's base. */
function Art({ id, at: [x, y] }: Node) {
  switch (id) {
    case "assets":
      return (
        <>
          <Block cx={x} cy={y} w={1.8} d={1.8} h={2.6} z={0.4} />
          <g transform={onLeft(x - 0.9, y + 0.9, 3)}>
            {[0, 1, 2, 3, 4].map((i) => <rect key={i} x=".25" y={0.35 + i * 0.45} width="1.3" height=".12" fill={i % 2 ? "#3a3a3e" : "#ff8a1f"} />)}
          </g>
        </>
      );
    case "findings":
      return (
        <>
          {[0, 1, 2].map((i) => (
            <g key={i}>
              <Block cx={x} cy={y} w={2.4} d={2.4} h={0.36} z={0.4 + i * 0.5} />
              <Block cx={x} cy={y} w={2.4} d={2.4} h={0.14} z={0.76 + i * 0.5} tone={i === 2 ? "orange" : "paper"} />
            </g>
          ))}
        </>
      );
    case "retests":
      return (
        <>
          <Block cx={x} cy={y} w={0.5} d={0.5} h={1} z={0.4} />
          <g className="float"><g className="bob">
            <Block cx={x} cy={y} w={2.4} d={2.4} h={0.25} z={1.4} />
            <g transform={onTop(x - 1.2, y - 1.2, 1.65)} fill="none" stroke="#ff8a1f" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke">
              <path d="M1.85 1.2A.65 .65 0 1 1 1.6 .69" vectorEffect="non-scaling-stroke" />
              <path d="M1.25 .5 1.62 .68 1.45 1.05" vectorEffect="non-scaling-stroke" />
            </g>
          </g></g>
        </>
      );
    case "decisions":
      return (
        <g className="float"><g className="bob slow">
          <Block cx={x} cy={y} w={2.2} d={2.8} h={0.12} z={1.5} tone="paper" />
          <g transform={onTop(x - 1.1, y - 1.4, 1.62)} vectorEffect="non-scaling-stroke">
            {[0.6, 1, 1.4].map((v) => <path key={v} d={`M.35 ${v}H1.5`} stroke="#c7bfb3" strokeWidth="3" vectorEffect="non-scaling-stroke" />)}
            <path d="M.55 2 .85 2.3 1.6 1.8" fill="none" stroke="#ff8a1f" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
          </g>
        </g></g>
      );
    case "agent":
      return (
        <>
          <Block cx={x + 0.3} cy={y + 1} w={2.2} d={0.9} h={0.08} z={0.4} />
          <Block cx={x} cy={y - 0.6} w={0.4} d={0.4} h={0.7} z={0.4} />
          <Block cx={x} cy={y - 0.6} w={2.8} d={0.25} h={1.8} z={1.1} />
          <g transform={onLeft(x - 1.4, y - 0.475, 2.9)}>
            <rect x=".14" y=".14" width="2.52" height="1.52" fill="#0b0b0c" />
            <text className="screen" x=".3" y=".62" fontSize=".34" fill="#ff8a1f">&gt;_ recall</text>
            <text className="screen" x=".3" y="1.08" fontSize=".28" fill="#8d8d91">3 findings</text>
            <text className="screen" x=".3" y="1.42" fontSize=".28" fill="#8d8d91">1 dead end</text>
          </g>
        </>
      );
    case "deadends":
      return (
        <>
          <Block cx={x - 1} cy={y} w={0.3} d={0.3} h={1.5} z={0.4} />
          <Block cx={x + 1} cy={y} w={0.3} d={0.3} h={1.5} z={0.4} />
          <Block cx={x} cy={y + 0.1} w={2.6} d={0.22} h={0.5} z={1.1} />
          <g transform={onLeft(x - 1.3, y + 0.21, 1.6)}>
            {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => <polygon key={i} points={`${i * 0.34},0 ${i * 0.34 + 0.17},0 ${i * 0.34 + 0.02},.5 ${i * 0.34 - 0.15},.5`} fill="#ff8a1f" />)}
          </g>
        </>
      );
  }
  return null;
}

export default function MemoryMap({ moving }: { moving: boolean }) {
  const svg = useRef<SVGSVGElement>(null);
  const movingRef = useRef(moving);
  const near = useRef(false);
  const [active, setActive] = useState(0);

  // SMIL packets follow the Motion switch
  useEffect(() => {
    movingRef.current = moving;
    const element = svg.current;
    if (!element) return;
    if (moving) element.unpauseAnimations(); else element.pauseAnimations();
  }, [moving]);

  // When nobody is pointing at it, the map tours its nodes
  useEffect(() => {
    if (!moving) return;
    const timer = setInterval(() => { if (!near.current) setActive((a) => (a + 1) % NODES.length); }, 2600);
    return () => clearInterval(timer);
  }, [moving]);

  // The scene tilts toward the pointer, and the node nearest it lights up
  useEffect(() => {
    const element = svg.current!;
    const wrap = element.parentElement!;
    const area = element.closest("section") ?? document.body;
    let goalX = 0, goalY = 0, x = 0, y = 0, frame = 0;
    const clamp = (v: number) => Math.max(-1, Math.min(1, v));
    const step = () => {
      x += (goalX - x) * 0.08;
      y += (goalY - y) * 0.08;
      wrap.style.setProperty("--mx", x.toFixed(3));
      wrap.style.setProperty("--my", y.toFixed(3));
      frame = Math.abs(goalX - x) + Math.abs(goalY - y) > 0.002 ? requestAnimationFrame(step) : 0;
    };
    const go = () => { if (!frame) frame = requestAnimationFrame(step); };
    const onMove = (event: PointerEvent) => {
      const box = element.getBoundingClientRect();
      if (movingRef.current) {
        goalX = clamp((event.clientX - box.left - box.width / 2) / (box.width / 2));
        goalY = clamp((event.clientY - box.top - box.height / 2) / (box.height / 2));
        go();
      }
      const sx = ((event.clientX - box.left) / box.width) * W;
      const sy = ((event.clientY - box.top) / box.height) * H;
      let best = -1, reach = 90;
      NODES.forEach(({ at }, i) => {
        const [px, py] = P(at[0], at[1], 1);
        const distance = Math.hypot(px - sx, py - sy);
        if (distance < reach) { reach = distance; best = i; }
      });
      near.current = best >= 0;
      if (best >= 0) setActive(best);
    };
    const onLeave = () => { goalX = 0; goalY = 0; near.current = false; go(); };
    area.addEventListener("pointermove", onMove);
    area.addEventListener("pointerleave", onLeave);
    return () => {
      area.removeEventListener("pointermove", onMove);
      area.removeEventListener("pointerleave", onLeave);
      cancelAnimationFrame(frame);
    };
  }, []);

  const order = NODES.map((node, i) => ({ node, i })).sort((a, b) => a.node.at[0] + a.node.at[1] - (b.node.at[0] + b.node.at[1]));
  const [lockX, lockY] = P(0, 0, 5.8);
  const [, beamTop] = P(0, 0, 4.6);
  const [, beamBottom] = P(0, 0, 1.8);
  const current = NODES[active];

  const node = ({ node: n, i }: { node: Node; i: number }) => (
    <g key={n.id} className={`node${i === active ? " on" : ""}`}>
      <g className="lift">
        <Block cx={n.at[0]} cy={n.at[1]} w={3.6} d={3.6} h={0.4} edge />
        <Art {...n} />
      </g>
      <text className="tag" transform={onTop(n.at[0] - 1.8, n.at[1] + 2.4, 0)} >{n.label}</text>
    </g>
  );

  return (
    <div className="map">
      <svg ref={svg} viewBox={`0 0 ${W} ${H}`} role="presentation">
        <g className="dots">
          {Array.from({ length: 11 }, (_, i) => Array.from({ length: 11 }, (_, j) => {
            const [cx, cy] = P(i * 2 - 10, j * 2 - 10);
            return <circle key={`${i}-${j}`} cx={cx.toFixed(1)} cy={cy.toFixed(1)} r="1.4" />;
          }))}
        </g>

        {NODES.map((n, i) => {
          const d = cable(n.at, n.out);
          return (
            <g key={n.id} className={`cable${i === active ? " on" : ""}`}>
              <path className="pipe" d={d} />
              <path className="flow" d={d} />
              {[0, 1].map((k) => (
                <polygon key={k} className="packet" points="-6,0 0,-3.5 6,0 0,3.5">
                  <animateMotion dur="3.4s" repeatCount="indefinite" begin={`${-(i * 0.55 + k * 1.7)}s`} path={d} />
                </polygon>
              ))}
            </g>
          );
        })}

        {order.filter(({ node: n }) => n.at[0] + n.at[1] < 0).map(node)}

        <g className="core">
          <Block cx={0} cy={0} w={5.4} d={5.4} h={0.45} edge />
          <polygon className="ring" points={pts(P(-2.2, -2.2, 0.45), P(2.2, -2.2, 0.45), P(2.2, 2.2, 0.45), P(-2.2, 2.2, 0.45))} />
          <Block cx={0} cy={0} w={3.8} d={3.8} h={0.45} z={0.45} />
          <Block cx={0} cy={0} w={2.6} d={2.6} h={0.9} z={0.9} tone="orange" />
          <text className="core-word" transform={onTop(-0.95, 0.55, 1.8)} fontSize=".5">MEMORY</text>
          <ellipse className="shade" cx={OX} cy={P(0, 0, 1.8)[1]} rx="34" ry="12" />
        </g>

        {order.filter(({ node: n }) => n.at[0] + n.at[1] >= 0).map(node)}

        <line className="beam" x1={OX} x2={OX} y1={beamTop} y2={beamBottom} />
        <g className="lock-move">
          <g className="bob">
            <svg x={lockX - 64} y={lockY - 54} width="128" height="107" viewBox="0 0 560 470" overflow="visible">
              <Mark className="lock" />
            </svg>
          </g>
        </g>

      </svg>
      <p className="map-caption"><span>{current.label}</span>{current.text}</p>
    </div>
  );
}
