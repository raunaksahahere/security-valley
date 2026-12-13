"use client";

import { useUser } from "@clerk/nextjs";
import { useCallback, useEffect, useState } from "react";
import { useApi, useDownload, type Account, type AssetEntry, type Memory } from "@/lib/api";
import { MCP_URL } from "@/lib/site";
import { ConnectPanel } from "./ConnectAgent";

const ACTIONS: Record<string, string> = {
  scan: "Assessment started",
  recall: "Memory read",
  retest: "Proofs handed out",
  retest_result: "Re-tested",
  finding: "Finding saved",
  dead_end: "Dead end saved",
  decision: "Decision saved",
  status: "Status changed",
  correct: "Corrected",
  ask: "Question asked",
  forget: "Erased",
  report: "Report written",
};

const REPORTS = [
  ["pdf", "PDF"],
  ["markdown", "Markdown"],
  ["json", "JSON"],
] as const;

const STATUSES = ["open", "regressed", "fixed", "accepted_risk", "false_positive"];

const when = (at: string) => new Date(at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
const label = (status: string) => status.replaceAll("_", " ");

// Everything shown here came from memory, some of it written by a target. React writes it as text.
export default function Dashboard() {
  const call = useApi();
  const { user } = useUser();
  const [account, setAccount] = useState<Account | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    setError("");
    call<Account>("account").then(setAccount).catch((e: Error) => setError(e.message));
  }, [call]);

  useEffect(load, [load]);

  return (
    <div className="wrap board">
      <header className="board-head">
        <h1>Your assets</h1>
        <p>Signed in as {user?.primaryEmailAddress?.emailAddress ?? "…"}. Everything your coding agent and the CLI remember about your assets, and what they did.</p>
      </header>

      {error && <p className="bad" role="alert">{error} <button type="button" className="plain" onClick={load}>Try again</button></p>}

      <section className="paper card-block" aria-labelledby="connect">
        <h2 id="connect">Connect your coding agent</h2>
        <p>Add the MCP server, then sign in from the agent with this account. Ask it to <code>scan</code> or <code>retest</code> an asset you own: it does the testing and Security Valley remembers.</p>
        <ConnectPanel url={account?.mcp_url ?? MCP_URL} />
      </section>

      <div className="board-grid">
        <section aria-labelledby="assets-head">
          <h2 id="assets-head" className="small-head">Assets {account && <span>{account.assets.length}</span>}</h2>
          {!account && !error && <p className="muted">Loading…</p>}
          {account && !account.assets.length && <p className="muted">Nothing yet. Ask your agent to scan an asset you own.</p>}
          <ul className="assets">
            {account?.assets.map((asset) => <Asset key={asset.space} asset={asset} onGone={load} />)}
          </ul>
        </section>

        <section aria-labelledby="history-head">
          <h2 id="history-head" className="small-head">Recent activity</h2>
          {account && !account.activity.length && <p className="muted">Nothing yet.</p>}
          <ol className="history">
            {account?.activity.map((event, i) => (
              <li key={i}>
                <time dateTime={event.at}>{when(event.at)}</time>
                <strong>{ACTIONS[event.action] ?? event.action}</strong>
                {event.asset && <span className="muted"> · {event.asset}</span>}
                {event.summary && <p>{event.summary}</p>}
              </li>
            ))}
          </ol>
        </section>
      </div>
    </div>
  );
}

function Asset({ asset, onGone }: { asset: AssetEntry; onGone: () => void }) {
  const call = useApi();
  const download = useDownload();
  const [memory, setMemory] = useState<Memory | null>(null);
  const [making, setMaking] = useState("");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function toggle() {
    setOpen(!open);
    if (memory || open) return;
    setBusy(true);
    try { setMemory(await call<Memory>(`assets/${asset.space}`)); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function forget() {
    if (!window.confirm(`Erase everything remembered about ${asset.identity}? This cannot be undone.`)) return;
    setBusy(true);
    try { await call(`assets/${asset.space}/forget`, {}); onGone(); }
    catch (e) { setError((e as Error).message); setBusy(false); }
  }

  async function report(format: string) {
    setMaking(format);
    setError("");
    try { await download(`assets/${asset.space}/report?format=${format}`); }
    catch (e) { setError((e as Error).message); }
    finally { setMaking(""); }
  }

  const counts = STATUSES.map((status) => [status, memory?.findings.filter((f) => f.status === status).length ?? 0] as const);

  return (
    <li className="asset">
      <button type="button" className="asset-row" aria-expanded={open} onClick={toggle}>
        <span className="asset-name">{asset.identity}</span>
        <span className="muted">last used {when(asset.last_used)}</span>
      </button>
      {open && (
        <div className="asset-body">
          <div className="report-row" role="group" aria-label={`Assessment report for ${asset.identity}`}>
            <span><strong>Analyst report</strong> <span className="muted">every finding with its proof, checks and history</span></span>
            {REPORTS.map(([format, name]) => (
              <button key={format} type="button" className="report-button" disabled={!!making} onClick={() => report(format)}>
                {making === format ? "Writing…" : name}
              </button>
            ))}
          </div>
          {busy && !memory && <p className="muted">Loading…</p>}
          {error && <p className="bad">{error}</p>}
          {memory && (
            <>
              <p className="pills">
                {counts.filter(([, n]) => n).map(([status, n]) => <span key={status} className={`pill ${status}`}>{n} {label(status)}</span>)}
                {!memory.findings.length && <span className="muted">No findings.</span>}
              </p>
              {memory.findings.map((f) => (
                <div key={f.id} className="finding">
                  <span className={`pill ${f.status}`}>{label(f.status)}</span> <strong>{f.title}</strong>
                  <span className="muted"> · {f.severity}{f.endpoint ? ` · ${f.endpoint}` : ""} · {f.id}</span>
                  <p className="muted">{f.history.map((e) => label(e.status)).filter((s, i, all) => s !== all[i - 1]).join(" → ")}</p>
                </div>
              ))}
              {!!memory.dead_ends.length && <h3>Dead ends</h3>}
              {memory.dead_ends.map((d, i) => <p key={i}>{d.area}: {d.attempted}. <span className="muted">{d.reason}</span></p>)}
              {!!memory.decisions.length && <h3>Decisions</h3>}
              {memory.decisions.map((d, i) => <p key={i}>{d.text}</p>)}
            </>
          )}
          <button type="button" className="plain" disabled={busy} onClick={forget}>Erase this asset&apos;s memory</button>
        </div>
      )}
    </li>
  );
}
