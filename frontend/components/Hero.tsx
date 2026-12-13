"use client";

import { useEffect, useId, useRef, useState } from "react";
import HeroSheets from "./HeroSheets";
import MemoryMap from "./MemoryMap";
import { Dot, Layers } from "./icons";

/**
 * Which picture the hero shows:
 * - "map": the isometric memory map (MemoryMap.tsx), mouse responsive, plain SVG
 * - "waves": the original wavy WebGL sheets with the floating padlock (HeroSheets.tsx)
 * Change this one word to switch back.
 */
const HERO_VISUAL: "map" | "waves" = "map";

const CORNERS = { tl: "M0 0H1A1 1 0 0 0 0 1Z", tr: "M1 0V1A1 1 0 0 0 0 0Z", br: "M1 0V1H0A1 1 0 0 0 1 0Z" };

/** The hero's cut-outs, each with two concave corners so every edge where it meets the hero is round. */
function Notch({ at, children }: { at: keyof typeof CORNERS; children?: React.ReactNode }) {
  return (
    <div className={`notch notch-${at}`}>
      {[1, 2].map((n) => (
        <svg key={n} className={`corner corner-${n}`} viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true">
          <path d={CORNERS[at]} />
        </svg>
      ))}
      {children}
    </div>
  );
}

/** Traces the cream shape, cut-outs and S-curves included, from the notches' real sizes. */
function outline(hero: HTMLElement) {
  const box = hero.getBoundingClientRect();
  const w = box.width, h = box.height;
  const R = parseFloat(getComputedStyle(hero).borderBottomLeftRadius) || 0;
  const cut = (name: string) => {
    const el = hero.querySelector<HTMLElement>(`.notch-${name}`);
    const r = el?.getBoundingClientRect();
    return el && r && r.width > 0 ? { el, r } : null;
  };
  const tl = cut("tl"), tr = cut("tr"), br = cut("br");
  const joint = (el: HTMLElement) => el.querySelector(".corner-2")!.getBoundingClientRect().width;
  const joined = Boolean(tl && tr && tl.r.right >= tr.r.left - 2);
  const arc = (r: number, sweep: 0 | 1, x: number, y: number) => `A${r} ${r} 0 0 ${sweep} ${x} ${y}`;
  const d: string[] = [`M0 ${h - R}`];
  if (tl && joined) {
    const bar = tl.r.bottom - box.top, j = joint(tl.el);
    d.push(`L0 ${bar + j}`, arc(j, 1, j, bar), `L${w - j} ${bar}`, arc(j, 1, w, bar + j));
  } else if (tl) {
    const a = tl.r.right - box.left, bar = tl.r.bottom - box.top;
    const j = joint(tl.el);
    d.push(`L0 ${bar + j}`, arc(j, 1, j, bar), `L${a - j} ${bar}`, arc(j, 0, a, bar - j), `L${a} ${j}`, arc(j, 1, a + j, 0));
  } else d.push(`L0 ${R}`, arc(R, 1, R, 0));
  if (joined) {
    // the top edge was drawn with the left cut-out
  } else if (tr) {
    const x = tr.r.left - box.left, bar = tr.r.bottom - box.top;
    const j = joint(tr.el);
    d.push(`L${x - j} 0`, arc(j, 1, x, j), `L${x} ${bar - j}`, arc(j, 0, x + j, bar), `L${w - j} ${bar}`, arc(j, 1, w, bar + j));
  } else d.push(`L${w - R} 0`, arc(R, 1, w, R));
  if (br) {
    const x = br.r.left - box.left, y = br.r.top - box.top;
    const j = joint(br.el);
    d.push(`L${w} ${y - j}`, arc(j, 1, w - j, y), `L${x + j} ${y}`, arc(j, 0, x, y + j), `L${x} ${h - j}`, arc(j, 1, x - j, h));
  } else d.push(`L${w} ${h - R}`, arc(R, 1, w - R, h));
  d.push(`L${R} ${h}`, arc(R, 1, 0, h - R), "Z");
  return d.join(" ");
}

/** A matte black band just outside the cream edge. */
function HeroOutline() {
  const ref = useRef<SVGSVGElement>(null);
  const [d, setD] = useState("");
  const clip = useId();

  useEffect(() => {
    const hero = ref.current?.parentElement;
    if (!hero) return;
    const draw = () => setD(outline(hero));
    const watch = new ResizeObserver(draw);
    watch.observe(hero);
    hero.querySelectorAll(".notch").forEach((n) => watch.observe(n));
    draw();
    return () => watch.disconnect();
  }, []);

  return (
    <svg ref={ref} className="hero-outline" aria-hidden="true">
      {/* Everything but the cream, which is shrunk by .75px so the band covers its anti-aliased edge */}
      <defs>
        <mask id={clip} maskUnits="userSpaceOnUse" x="-10%" y="-10%" width="120%" height="120%">
          <rect x="-10%" y="-10%" width="120%" height="120%" fill="#fff" />
          <path d={d} fill="#000" stroke="#fff" strokeWidth="1.5" />
        </mask>
      </defs>
      <g mask={`url(#${clip})`}>
        <path className="ring-matte" d={d} />
      </g>
    </svg>
  );
}

export default function Hero() {
  const [moving, setMoving] = useState(true);
  const [memory, setMemory] = useState(true);

  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) setMoving(false);
  }, []);

  return (
    <section className={`paper hero${moving ? "" : " still"}${memory ? "" : " forgetful"}`}>
      <Notch at="tl" />
      <Notch at="tr" />
      <div className="hero-grid">
        <div>
          <h1>
            <span className="rise"><span>The bug you fixed in March is back. </span></span>
            <span className="rise"><span><Layers />Your scanner thinks it is new.</span></span>
          </h1>
          <p className="actions">
            <a className="arrow" href="#demo"><Dot />Watch it remember</a>
            <a className="arrow" href="#install"><Dot />Connect your agent</a>
          </p>
          <p className="lead">
            Security Valley gives your coding agent a long memory for security testing. Connect it as an MCP server, sign in, and it keeps every finding, dead end and team decision for each asset, so the next assessment starts where the last one stopped.
          </p>
        </div>
        {HERO_VISUAL === "map" ? (
          <div className="object-map" aria-hidden="true">
            <MemoryMap moving={moving} memory={memory} />
          </div>
        ) : (
          <div className="object" aria-hidden="true">
            <HeroSheets moving={moving} />
            <img src="/logo-mark.svg" alt="" width={560} height={470} />
          </div>
        )}
      </div>
      <Notch at="br">
        <span id="sv-label" className="sv-label">Security Valley</span>
        <button type="button" role="switch" className="sv-switch" aria-checked={memory} aria-labelledby="sv-label" onClick={() => setMemory(!memory)}>
          <span className="sv-knob" />
        </button>
      </Notch>
      <HeroOutline />
    </section>
  );
}
