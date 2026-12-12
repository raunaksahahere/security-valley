"use client";

import { useEffect, useRef, useState } from "react";

const R = 20; // corner radius
const W = 68; // size of the cut-out that holds the number
const H = 60;
const I = 0.5; // keeps the 1px line inside the card

function outline(w: number, h: number) {
  const corner = (x: number, y: number, sweep = 1) => `A${R} ${R} 0 0 ${sweep} ${x} ${y}`;
  return `M${W + R} ${I}H${w - R}${corner(w - I, R)}V${h - R}${corner(w - R, h - I)}H${R}${corner(I, h - R)}V${H + R}${corner(R, H)}H${W - R}${corner(W, H - R, 0)}V${R}${corner(W + R, I)}Z`;
}

export default function Card({ number, art, title, children }: { number: string; art: string; title: string; children: React.ReactNode }) {
  const ref = useRef<HTMLLIElement>(null);
  const [path, setPath] = useState("");

  useEffect(() => {
    const card = ref.current!;
    const observer = new ResizeObserver(() => setPath(outline(card.offsetWidth, card.offsetHeight)));
    observer.observe(card);
    return () => observer.disconnect();
  }, []);

  return (
    <li ref={ref}>
      <svg className="outline" aria-hidden="true"><path d={path} /></svg>
      <span className="number" aria-hidden="true">/ {number}</span>
      <img src={art} alt="" width={300} height={260} loading="lazy" />
      <h3>{title}</h3>
      <p>{children}</p>
    </li>
  );
}
