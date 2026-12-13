"use client";

import { useEffect, useRef, useState } from "react";

const I = 0.5; // keeps the 1px line inside the card

function outline(w: number, h: number) {
  // Corner radius and the cut-out that holds the number, smaller on narrow (phone) cards
  const [R, W, H] = w < 240 ? [10, 40, 34] : [20, 68, 60];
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
