"use client";

import { useEffect, useState } from "react";
import HeroSheets from "./HeroSheets";
import { Dot, Layers } from "./icons";

export default function Hero() {
  const [moving, setMoving] = useState(true);

  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) setMoving(false);
  }, []);

  return (
    <section className={`paper hero${moving ? "" : " still"}`}>
      <div className="notch notch-tl" />
      <div className="notch notch-tr" />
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
        <div className="object" aria-hidden="true">
          <HeroSheets moving={moving} />
          <img src="/logo-mark.svg" alt="" width={560} height={470} />
        </div>
      </div>
      <div className="notch notch-br">
        <span id="motion-label">Motion</span>
        <div id="motion" role="group" aria-labelledby="motion-label">
          {[true, false].map((on) => (
            <button key={String(on)} type="button" aria-pressed={moving === on} onClick={() => setMoving(on)}>{on ? "On" : "Off"}</button>
          ))}
        </div>
      </div>
    </section>
  );
}
