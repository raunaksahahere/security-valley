"use client";

import { useUser } from "@clerk/nextjs";
import { useCallback, useEffect, useState } from "react";
import { useApi, type Account, type AssetEntry, type Memory } from "@/lib/api";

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
};

const STATUSES = ["open", "regressed", "fixed", "accepted_risk", "false_positive"];

const when = (at: string) => new Date(at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
const label = (status: string) => status.replaceAll("_", " ");

function snippets(url: string) {
  return [
    { name: "Claude Code", code: `claude mcp add --transport http security-valley ${url}\n# then type /mcp, pick security-valley and sign in` },
    { name: "Codex", code: `# ~/.codex/config.toml\n[mcp_servers.security-valley]\nurl = "${url}"\n\n# then sign in\ncodex mcp login security-valley` },
    { name: "Cursor", code: `// .cursor/mcp.json\n{ "mcpServers": { "security-valley": { "url": "${url}" } } }` },
    { name: "This CLI", code: "securityvalley login\nsecurityvalley retest -t https://staging.example.com" },
  ];
}

// Everything shown here came from memory, some of it written by a target. React writes it as text.
export default function Dashboard() {
  const call = useApi();
  const { user } = useUser();
  const [account, setAccount] = useState<Account | null>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState(0);

  const load = useCallback(() => {
    setError("");
    call<Account>("account").then(setAccount).catch((e: Error) => setError(e.message));
  }, [call]);

  useEffect(load, [load]);

  const url = account?.mcp_url ?? "https://…/mcp";
  const shown = snippets(url);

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
        <div className="tabs" role="tablist">
          {shown.map((s, i) => (
            <button key={s.name} type="button" role="tab" aria-selected={tab === i} onClick={() => setTab(i)}>{s.name}</button>
          ))}
        </div>
        <pre tabIndex={0}><code>{shown[tab].code}</code></pre>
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
  const [memory, setMemory] = useState<Memory | null>(null);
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

  const counts = STATUSES.map((status) => [status, memory?.findings.filter((f) => f.status === status).length ?? 0] as const);

  return (
    <li className="asset">
      <button type="button" className="asset-row" aria-expanded={open} onClick={toggle}>
        <span className="asset-name">{asset.identity}</span>
        <span className="muted">last used {when(asset.last_used)}</span>
      </button>
      {open && (
        <div className="asset-body">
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
