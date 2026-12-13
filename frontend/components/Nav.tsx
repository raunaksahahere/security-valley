"use client";

import { UserButton, useAuth } from "@clerk/nextjs";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import ConnectAgent from "./ConnectAgent";
import { Dot, Mark } from "./icons";

const LINKS = [
  { id: "demo", label: "Try it" },
  { id: "changes", label: "What changes" },
  { id: "commands", label: "Tools" },
  { id: "install", label: "Connect" },
];

export default function Nav() {
  const { isSignedIn } = useAuth();
  const home = usePathname() === "/";
  const [open, setOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const [tucked, setTucked] = useState(false);
  const [active, setActive] = useState("");
  const menu = useRef<HTMLButtonElement>(null);
  const row = useRef<HTMLDivElement>(null);

  // The hero's top cut-outs follow the bar: one fits the logo, the other whatever buttons show.
  useEffect(() => {
    const bar = row.current!;
    const root = document.documentElement.style;
    const fit = () => {
      const box = bar.getBoundingClientRect();
      const brand = bar.querySelector(".brand")!.getBoundingClientRect();
      const lefts = [...bar.querySelectorAll(".bar-actions > *, .menu")]
        .map((element) => element.getBoundingClientRect())
        .filter((rect) => rect.width > 0)
        .map((rect) => rect.left);
      root.setProperty("--bar-start", `${Math.ceil(brand.right - box.left + 20)}px`);
      root.setProperty("--bar-end", `${Math.ceil(box.right - Math.min(box.right - 56, ...lefts) + 8)}px`);
    };
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(bar);
    bar.querySelectorAll(".brand, .bar-actions").forEach((element) => observer.observe(element));
    return () => observer.disconnect();
  }, [isSignedIn]);

  useEffect(() => {
    let last = window.scrollY;
    const onScroll = () => {
      const y = window.scrollY;
      setScrolled(y > 50);
      // Out of the way while reading down the page, back as soon as you scroll up
      if (Math.abs(y - last) > 6) {
        setTucked(y > 320 && y > last);
        last = y;
      }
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
    <header className={`bar${scrolled || !home ? " scrolled" : ""}${open ? " open" : ""}${tucked && !open ? " tucked" : ""}`}>
      <div className="bar-row" ref={row}>
        <Link href="/" className="brand"><Mark /><span className="wordmark">Security <b>Valley</b></span></Link>
        <nav id="links" aria-label="Page">
          {LINKS.map(({ id, label }) => (
            <a key={id} href={`${home ? "" : "/"}#${id}`} aria-current={home && active === id ? "location" : undefined} onClick={() => setOpen(false)}>{label}</a>
          ))}
          {isSignedIn && <Link href="/dashboard" aria-current={home ? undefined : "page"} onClick={() => setOpen(false)}>Your assets</Link>}
          <div className="menu-extra">
            <ConnectAgent className="nav-connect" label="Connect agent" />
            {!isSignedIn && <Link className="source signin" href="/sign-in" onClick={() => setOpen(false)}><Dot />Sign in</Link>}
          </div>
        </nav>
        <div className="bar-actions">
          <ConnectAgent className="nav-connect" label="Connect agent" />
          {isSignedIn
            ? <span className="account"><UserButton /></span>
            : <Link className="source signin" href="/sign-in"><Dot />Sign in</Link>}
        </div>
        <button ref={menu} type="button" className="menu" aria-expanded={open} aria-controls="links" aria-label="Menu" onClick={() => setOpen(!open)}>
          <span /><span />
        </button>
      </div>
    </header>
  );
}
