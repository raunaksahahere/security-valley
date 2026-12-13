"use client";

import { useEffect, useState } from "react";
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
    </section>
  );
}
