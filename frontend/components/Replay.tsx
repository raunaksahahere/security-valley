"use client";

import { useEffect, useRef, useState } from "react";
import { Mark } from "@/components/icons";

// Releases 1 to 3 are the live demo's real run; release 4 is the clean check a team wants to reach.
const NODES = [210, 460, 710, 960];
const Y = 250;
const BUGS = [3, 11]; // the two tries that hit a bug: search and orders
const MEMORY_Y = 90;
const END = 36;
const TALL_DROP = 60; // on a phone, room above release 1 so its fan clears the "Your shop" label
const SPEED = 1.5; // the CSS transitions in .story are shortened to match

// What each later release finds where the two bugs were, and the step its check starts.
const LATER = [
  { start: 20, found: ["fixed", "bug"], tag: "fixed", label: "Release 2: a fix", big: "2 tries", small: "saw the fix" },
  { start: 25, found: ["bug back", "bug"], tag: "it's back!", label: "Release 3: new code", big: "2 tries", small: "caught it coming back" },
  { start: 30, found: ["fixed", "fixed"], tag: "fixed", label: "Release 4: both fixed", big: "2 tries", small: "all clear" },
];
const COLUMNS = [
  { label: "Release 1", big: "15 tries", small: "found 2 bugs", n: 16 },
  ...LATER.map((l) => ({ ...l, n: l.start + 1 })),
];

type Point = [number, number];

function tip(x: number, i: number): Point {
  const angle = ((i / 14) * 140 - 70) * (Math.PI / 180);
  return [x + 110 * Math.sin(angle), Y + 30 + 95 * Math.cos(angle)];
}

const draw = (on: boolean) => ({ pathLength: 1, strokeDasharray: 1, strokeDashoffset: on ? 0 : 1 });

export default function Replay() {
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [tall, setTall] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // Phones get the drawing on its side: the branches run down the screen.
    const narrow = window.matchMedia("(max-width: 640px)");
    const fit = () => setTall(narrow.matches);
    fit();
    narrow.addEventListener("change", fit);
    // Reduced motion shows the finished drawing; otherwise it starts once it scrolls into view.
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setStep(END);
      return () => narrow.removeEventListener("change", fit);
    }
    const seen = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) { setPlaying(true); seen.disconnect(); }
    }, { threshold: 0.3 });
    if (box.current) seen.observe(box.current);
    return () => { seen.disconnect(); narrow.removeEventListener("change", fit); };
  }, []);

  useEffect(() => {
    if (!playing) return;
    const wait = (step === END ? 4500 : step < 16 ? 160 : 900) / SPEED;
    const timer = setTimeout(() => setStep((s) => (s >= END ? 0 : s + 1)), wait);
    return () => clearTimeout(timer);
  }, [step, playing]);

  const at = (n: number) => (step >= n ? "step on" : "step");
  // The drawing is laid out wide; on its side, across becomes down, squeezed to fit a phone.
  const P = ([x, y]: Point): Point => (tall ? [50 + (y - MEMORY_Y) * 0.75, x + TALL_DROP] : [x, y]);
  const seg = (a: Point, b: Point) => { const [x1, y1] = P(a); const [x2, y2] = P(b); return { x1, y1, x2, y2 }; };
  const dot = (p: Point) => { const [cx, cy] = P(p); return { cx, cy }; };
  const curve = (...p: Point[]) => `M${P(p[0])}C${P(p[1])} ${P(p[2])} ${P(p[3])}`;
  const up = (x: number) => curve([x, Y], [x + 40, 150], [x + 50, MEMORY_Y], [x + 110, MEMORY_Y]);
  const down = (x: number) => curve([x - 110, MEMORY_Y], [x - 50, MEMORY_Y], [x - 40, 150], [x, Y]);
  // A tag sits centred under its tip when wide, beside it when on its side.
  const tag = (p: Point) => {
    const [x, y] = P(p);
    return tall ? { x: x + 14, y: y + 7 } : { x, y: y + 34 };
  };
  const line = (r: number, row: number) =>
    tall ? { x: 318, y: NODES[r] + TALL_DROP + [0, 16, 28, 0][r] + [-30, 18, 52][row] } : { x: NODES[r], y: [460, 510, 544][row] };

  return (
    <div ref={box} className={`story paper ${tall ? "tall" : ""}`}>
      <svg viewBox={tall ? "0 0 600 1160" : "0 0 1100 570"} role="img" aria-label="Release 1 is checked with 15 tries and 2 bugs are found. Security Valley remembers them. Release 2 is checked with only 2 tries, straight to where the bugs were, and one is fixed. Release 3 takes 2 tries and catches that bug coming back. Release 4 takes 2 tries and both bugs are fixed.">
        <g className={at(17)}>
          <Mark className="story-mark" x={tall ? 16 : 40} y={tall ? 16 : MEMORY_Y - 30} width={64} height={54} />
          <text className="lane brand" x={tall ? 92 : 116} y={tall ? 48 : MEMORY_Y + 4}>Security <tspan>Valley</tspan></text>
          <text className="lane-sub" x={tall ? 92 : 116} y={tall ? 78 : MEMORY_Y + 30}>remembers</text>
        </g>
        <line className="memory" {...seg([NODES[0] + 110, MEMORY_Y], [1060, MEMORY_Y])} {...draw(step >= 17)} />
        <text className="lane" x={tall ? 184 : 40} y={tall ? 140 : Y - 30}>Your shop</text>
        <line className="branch" {...seg([tall ? 90 : 40, Y], [1060, Y])} />

        {/* Release 1: nothing remembered, so the check spreads everywhere */}
        {Array.from({ length: 15 }, (_, i) => {
          const t = tip(NODES[0], i);
          const bug = BUGS.includes(i) && step >= 16;
          return (
            <g key={i}>
              <line className="try" {...seg([NODES[0], Y], t)} {...draw(step > i)} />
              <circle className={`end ${at(i + 1)} ${bug ? "bug" : ""}`} {...dot(t)} r={bug ? 10 : 6} />
            </g>
          );
        })}
        <text className={`tag ${at(16)}`} {...tag(tip(NODES[0], 3))}>bug</text>
        <text className={`tag ${at(16)}`} {...tag(tip(NODES[0], 11))}>bug</text>

        {/* Later releases: recalled, so it goes straight to the two places it remembers */}
        {LATER.map(({ start, found, tag: first }, r) => {
          const x = NODES[r + 1];
          return (
            <g key={x}>
              <path className="link" d={up(NODES[r])} {...draw(step >= start - 3)} />
              <path className="link" d={down(x)} {...draw(step >= start - 1)} />
              {BUGS.map((i, k) => {
                const state = step >= start + 1 ? found[k] : "";
                return (
                  <g key={i}>
                    <line className="try" {...seg([x, Y], tip(x, i))} {...draw(step >= start)} />
                    <circle className={`end ${at(start)} ${state}`} {...dot(tip(x, i))} r={state ? 10 : 6} />
                  </g>
                );
              })}
              <text className={`tag ${found[0] === "fixed" ? "good" : ""} ${at(start + 1)}`} {...tag(tip(x, 3))}>{first}</text>
              {found[1] === "fixed" && <text className={`tag good ${at(start + 1)}`} {...tag(tip(x, 11))}>fixed</text>}
            </g>
          );
        })}

        {NODES.map((x, r) => (
          <circle key={x} className={`node ${at([0, 18, 23, 28][r])}`} {...dot([x, Y])} r="14" />
        ))}

        {COLUMNS.map(({ label, big, small, n }, r) => (
          <g key={label} className={at(n)}>
            <text className="release" {...line(r, 0)}>{label}</text>
            <text className="count" {...line(r, 1)}>{big}</text>
            <text className="caption" {...line(r, 2)}>{small}</text>
          </g>
        ))}
      </svg>
      <button type="button" className="story-play" onClick={() => setPlaying(!playing)}>{playing ? "Pause" : "Play"}</button>
    </div>
  );
}
