"use client";

import { useEffect, useRef, useState } from "react";

/** Section heading that slides in, with a line that draws itself, the first time it is seen. */
export default function SectionHead({ title, children }: { title: string; children?: React.ReactNode }) {
  const ref = useRef<HTMLElement>(null);
  const [waiting, setWaiting] = useState(false);

  useEffect(() => {
    setWaiting(true); // only once scripts run, so the heading is never lost without them
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      setWaiting(false);
      observer.disconnect();
    }, { threshold: 0.3 });
    observer.observe(ref.current!);
    return () => observer.disconnect();
  }, []);

  return (
    <header ref={ref} className={`head${waiting ? " waiting" : ""}`}>
      <h2>{title}</h2>
      {children}
    </header>
  );
}
