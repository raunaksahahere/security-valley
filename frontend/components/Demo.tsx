"use client";

import { useAuth } from "@clerk/nextjs";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useApi, type Assessment, type Line, type Memory } from "@/lib/api";
import { Dot } from "./icons";

const RELEASES = [1, 2, 3];

function summarize(memory: Memory): string[] {
  return [
    ...memory.findings.map(({ title, history }) => {
      const statuses = history.map((event) => event.status.replaceAll("_", " "));
      return `${title}: ${statuses.filter((status, i) => status !== statuses[i - 1]).join(", then ")}`;
    }),
    ...memory.dead_ends.map((deadEnd) => `Dead end at ${deadEnd.area}: ${deadEnd.reason}`),
    ...memory.decisions.map((decision) => `You said: ${decision.text}`),
  ];
}

const problem = (error: unknown): Line => ({ kind: "bad", text: error instanceof Error ? error.message : "Something went wrong." });

/** The showcase needs an account, so each visitor's memory is their own. */
export default function Demo() {
  const { isLoaded, isSignedIn } = useAuth();
  if (!isLoaded) return <div className="demo"><div className="terminal" aria-busy="true" /></div>;
  if (!isSignedIn) {
    return (
      <div className="demo signed-out lime">
        <h3>Sign in to try it</h3>
        <p>The demo keeps what it learns in your own memory, so you can close the tab, come back and see it recalled. It takes an email and a password.</p>
        <div className="actions">
          <Link className="cap cap-solid" href="/sign-in?redirect_url=/%23demo"><Dot />Sign in</Link>
          <Link className="cap cap-line" href="/sign-up?redirect_url=/%23demo"><Dot />Create an account</Link>
        </div>
      </div>
    );
  }
  return <Showcase />;
}

// Remembered content is never trusted as markup. React writes all of it as text.
function Showcase() {
  const call = useApi();
  const recall = useCallback(async () => summarize(await call<Memory>("memory")), [call]);
  const [lines, setLines] = useState<Line[]>([
    { kind: "info", text: "Start with release 1. The first run can take a minute while the server wakes up." },
  ]);
  const [remembered, setRemembered] = useState<string[]>([]);
  const [counts, setCounts] = useState<{ off?: number; on?: number }>({});
  const [useMemory, setUseMemory] = useState(true);
  const [decision, setDecision] = useState("");
  const [busy, setBusy] = useState(false);
  const output = useRef<HTMLDivElement>(null);

  const write = (...added: Line[]) => setLines((before) => [...before, ...added]);

  useEffect(() => {
    output.current?.scrollTo(0, output.current.scrollHeight);
  }, [lines]);

  useEffect(() => {
    let left = false;
    setBusy(true);
    recall()
      .then((found) => {
        if (left) return;
        setRemembered(found);
        if (found.length) write({ kind: "memory", text: "Welcome back. What you did before was recalled from Geniffy. Assess another release." });
      })
      .catch((error) => { if (!left) write(problem(error)); })
      .finally(() => { if (!left) setBusy(false); });
    return () => { left = true; };
  }, [recall]);

  async function run(work: () => Promise<void>) {
    setBusy(true);
    try { await work(); } catch (error) { write(problem(error)); } finally { setBusy(false); }
  }

  const assess = (release: number) => run(async () => {
    write({ kind: "command", text: `Assess shop.test, release ${release}${useMemory ? "" : ", memory off"}` });
    const result = await call<Assessment>("assess", { release, use_memory: useMemory });
    write(...result.lines, { kind: "info", text: `${result.requests} requests sent` });
    const recalled = result.lines.some((line) => line.text.startsWith("Recalled"));
    setCounts((before) => ({ ...before, [recalled ? "on" : "off"]: result.requests }));
    setRemembered(await recall());
  });

  function remember(event: FormEvent) {
    event.preventDefault();
    run(async () => {
      await call("decisions", { text: decision.trim() });
      setDecision("");
      setRemembered(await recall());
    });
  }

  const forget = () => run(async () => {
    await call("forget", {});
    setCounts({});
    setRemembered(await recall());
    write({ kind: "memory", text: "Everything this demo remembered for you was erased from Geniffy." });
  });

  return (
    <div className="demo">
      <div className="terminal">
        <div className="controls">
          {RELEASES.map((release) => (
            <button key={release} type="button" disabled={busy} onClick={() => assess(release)}>Assess release {release}</button>
          ))}
          <label><input type="checkbox" checked={useMemory} onChange={(event) => setUseMemory(event.target.checked)} /> Use memory</label>
        </div>
        <div ref={output} id="output" role="log" aria-label="Assessment output" tabIndex={0}>
          {lines.map((line, i) => <p key={i} className={line.kind}>{line.text}</p>)}
        </div>
      </div>
      <aside className="paper">
        <h3>Requests sent to the shop</h3>
        <div className="counts">
          <p><strong>{counts.off ?? "-"}</strong>without recall</p>
          <p><strong>{counts.on ?? "-"}</strong>with recall</p>
        </div>
        <h3>Remembered in Geniffy</h3>
        <ul id="memory">
          {(remembered.length ? remembered : ["Nothing yet."]).map((text, i) => <li key={i}>{text}</li>)}
        </ul>
        <form id="decide" onSubmit={remember}>
          <label htmlFor="decision">Tell it something to remember</label>
          <input id="decision" required minLength={3} maxLength={200} placeholder="Order 2 is public test data" value={decision} onChange={(event) => setDecision(event.target.value)} />
          <button disabled={busy}>Remember</button>
        </form>
        <button type="button" className="plain" disabled={busy} onClick={forget}>Forget everything in this demo</button>
      </aside>
    </div>
  );
}
