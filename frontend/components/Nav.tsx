"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Dot, Mark } from "./icons";

const LINKS = [
  { id: "demo", label: "Try it" },
  { id: "changes", label: "What changes" },
  { id: "commands", label: "Commands" },
  { id: "install", label: "Install" },
];

export default function Nav() {
  const [open, setOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const [active, setActive] = useState("");
  const menu = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const onScroll = () => {
      setScrolled(window.scrollY > 50);
      // The last section is too short to reach the top, so the end of the page counts as it
      const atEnd = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 8;
      const current = LINKS.find(({ id }) => {
        const box = document.getElementById(id)?.getBoundingClientRect();
        return box && box.top <= 140 && box.bottom > 140;
      });
      setActive(atEnd ? LINKS[LINKS.length - 1].id : (current?.id ?? ""));
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      menu.current?.focus();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <header className={`bar${scrolled ? " scrolled" : ""}${open ? " open" : ""}`}>
      <div className="bar-row">
        <Link href="/" className="brand"><Mark />Security Valley</Link>
        <nav id="links" aria-label="Page">
          {LINKS.map(({ id, label }) => (
            <a key={id} href={`#${id}`} aria-current={active === id ? "location" : undefined} onClick={() => setOpen(false)}>{label}</a>
          ))}
        </nav>
        <a className="source" href="https://github.com/raunaksahahere/security-valley"><Dot />View on GitHub</a>
        <button ref={menu} type="button" className="menu" aria-expanded={open} aria-controls="links" aria-label="Menu" onClick={() => setOpen(!open)}>
          <span /><span />
        </button>
      </div>
    </header>
  );
}
