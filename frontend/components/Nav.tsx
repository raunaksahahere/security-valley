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
  const [active, setActive] = useState("");
  const menu = useRef<HTMLButtonElement>(null);
  const row = useRef<HTMLDivElement>(null);
  const indicator = useRef<HTMLSpanElement>(null);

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
      const start = Math.ceil(brand.right - box.left + (box.width < 700 ? 12 : 20));
      const end = Math.ceil(box.right - Math.min(box.right - 56, ...lefts) + 8);
      root.setProperty("--bar-start", `${start}px`);
      root.setProperty("--bar-end", `${end}px`);
      // Too little hero left between the two cut-outs on narrow phones: join them into one strip
      document.documentElement.toggleAttribute("data-tight-bar", box.width - start - end < 100);
    };
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(bar);
    bar.querySelectorAll(".brand, .bar-actions").forEach((element) => observer.observe(element));
    return () => observer.disconnect();
  }, [isSignedIn]);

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

  // One orange pill slides between the links to the section you're in
  useEffect(() => {
    const pill = indicator.current;
    if (!pill) return;
    const place = () => {
      const link = pill.parentElement?.querySelector<HTMLElement>('a[aria-current="location"]');
      const show = Boolean(link && (scrolled || !home));
      if (show && link) {
        const first = !pill.classList.contains("on");
        if (first) pill.style.transition = "none"; // appear in place, then slide from there
        pill.style.setProperty("--ind-x", `${link.offsetLeft}px`);
        pill.style.setProperty("--ind-w", `${link.offsetWidth}px`);
        if (first) { void pill.offsetWidth; pill.style.transition = ""; }
      }
      pill.classList.toggle("on", show);
    };
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [active, scrolled, home]);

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
    <header className={`bar${scrolled || !home ? " scrolled" : ""}${open ? " open" : ""}`}>
      <div className="bar-row" ref={row}>
        <Link href="/" className="brand"><Mark /><span className="wordmark">Security <b>Valley</b></span></Link>
        <nav id="links" aria-label="Page">
          <span ref={indicator} className="nav-ind" aria-hidden="true" />
          {LINKS.map(({ id, label }) => (
            <a key={id} href={`${home ? "" : "/"}#${id}`} aria-current={home && active === id ? "location" : undefined} onClick={() => setOpen(false)}>{label}</a>
          ))}
          {isSignedIn && <Link href="/dashboard" aria-current={home ? undefined : "page"} onClick={() => setOpen(false)}>Your assets</Link>}
          <div className="menu-extra">
            <ConnectAgent className="nav-connect" label="Connect agent" />
            {!isSignedIn && <Link className="source signin" href="/sign-in" onClick={() => setOpen(false)}><Dot />Sign in/up</Link>}
          </div>
        </nav>
        <div className="bar-actions">
          <ConnectAgent className="nav-connect" label="Connect agent" />
          {isSignedIn
            ? <span className="account"><UserButton /></span>
            : <Link className="source signin" href="/sign-in"><Dot />Sign in/up</Link>}
        </div>
        <button ref={menu} type="button" className="menu" aria-expanded={open} aria-controls="links" aria-label="Menu" onClick={() => setOpen(!open)}>
          <span /><span />
        </button>
      </div>
    </header>
  );
}
