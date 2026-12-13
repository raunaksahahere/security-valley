"use client";

import { useUser } from "@clerk/nextjs";
import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useApi, useDownload, type Account } from "@/lib/api";
import { isOpen, type Report } from "@/lib/report";
import { MCP_URL } from "@/lib/site";
import ConnectAgent from "./ConnectAgent";
import { ActivityTab, AssetsTab, FindingsTab, OverviewTab, ReportsTab, RetestsTab, SurfaceTab, type Engagement } from "./dash/Tabs";

const TABS = [
  ["overview", "Overview"],
  ["findings", "Findings"],
  ["retests", "Retests"],
  ["surface", "Attack surface"],
  ["reports", "Reports"],
  ["activity", "Activity"],
  ["assets", "Assets"],
] as const;
export type Tab = (typeof TABS)[number][0];

export const SAMPLE = "sample";
const PICKED = "sv-dashboard-asset";
const SIGNED = "sv-report-engagement";

// Everything shown here came from memory, some of it written by a target. React writes it as text.
export default function Dashboard() {
  const call = useApi();
  const download = useDownload();
  const { user } = useUser();
  const [account, setAccount] = useState<Account | null>(null);
  const [picked, setPicked] = useState("");
  const [data, setData] = useState<Report | null>(null);
  const [tab, setTab] = useState<Tab>("overview");
  const [focus, setFocus] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [making, setMaking] = useState("");
  const [issued, setIssued] = useState(0);
  const [engagement, setEngagement] = useState<Engagement>({ client: "", prepared_by: "", reviewed_by: "" });
  const tabs = useRef<HTMLDivElement>(null);

  const loadAccount = useCallback(() => {
    setError("");
    call<Account>("account")
      .then((found) => {
        setAccount(found);
        const saved = localStorage.getItem(PICKED) ?? "";
        const known = found.assets.some((a) => a.space === saved) || saved === SAMPLE;
        setPicked(known ? saved : (found.assets[0]?.space ?? ""));
      })
      .catch((e: Error) => setError(e.message));
  }, [call]);

  useEffect(loadAccount, [loadAccount]);
  useEffect(() => {
    const saved = localStorage.getItem(SIGNED);
    if (saved) try { setEngagement({ client: "", prepared_by: "", reviewed_by: "", ...JSON.parse(saved) }); } catch { /* ignore a damaged value */ }
    const hash = window.location.hash.slice(1);
    if (TABS.some(([id]) => id === hash)) setTab(hash as Tab);
  }, []);

  useEffect(() => {
    setData(null);
    setFocus(null);
    if (!picked) return;
    localStorage.setItem(PICKED, picked);
    setLoading(true);
    setError("");
    call<Report>(picked === SAMPLE ? "sample/assessment" : `assets/${picked}/assessment`)
      .then(setData)
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  }, [picked, call]);

  function show(next: Tab) {
    setTab(next);
    history.replaceState(null, "", `#${next}`);
  }

  function sign(next: Engagement) {
    setEngagement(next);
    localStorage.setItem(SIGNED, JSON.stringify(next));
  }

  async function report(format: "pdf" | "markdown" | "json") {
    setMaking(format);
    setError("");
    const query = new URLSearchParams({ format });
    for (const [key, value] of Object.entries(engagement)) if (value.trim()) query.set(key, value.trim());
    try {
      await download(`${picked === SAMPLE ? "sample" : `assets/${picked}`}/report?${query}`);
      setIssued((n) => n + 1);
    }
    catch (e) { setError((e as Error).message); }
    finally { setMaking(""); }
  }

  // Arrow keys move between tabs, as in any tab list
  function onKey(event: KeyboardEvent) {
    const order = TABS.map(([id]) => id);
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    const next = order[(order.indexOf(tab) + step + order.length) % order.length];
    show(next);
    tabs.current?.querySelector<HTMLButtonElement>(`#tab-${next}`)?.focus();
  }

  const assets = account?.assets ?? [];
  const sample = picked === SAMPLE;
  const open = data?.findings.filter(isOpen).length ?? 0;
  const name = data?.asset.identity ?? assets.find((a) => a.space === picked)?.identity;

  return (
    <div className="dash">
      <header className="dash-head">
        <div className="dash-title">
          <p className="kicker">Security dashboard{user?.primaryEmailAddress ? ` · ${user.primaryEmailAddress.emailAddress}` : ""}</p>
          <h1>{name ?? (account ? "Your assets" : "Loading…")}</h1>
          {data && (
            <p className="dash-sub">
              {data.asset.base_url && <code>{data.asset.base_url}</code>}
              <span>{data.summary.overall_risk}</span>
              <span>{open} unresolved</span>
            </p>
          )}
        </div>
        <div className="dash-tools">
          {(assets.length > 0 || sample) && (
            <label className="picker">
              <span className="sr-only">Asset</span>
              <select value={picked} onChange={(e) => setPicked(e.target.value)}>
                {assets.map((a) => <option key={a.space} value={a.space}>{a.identity}</option>)}
                <option value={SAMPLE}>Sample · demo shop</option>
              </select>
            </label>
          )}
          <ConnectAgent className="dash-ghost" label="Connect agent" url={account?.mcp_url ?? MCP_URL} />
          {data && (
            <button type="button" className="dash-primary" disabled={!!making} onClick={() => report("pdf")}>
              {making === "pdf" ? "Writing PDF…" : "Download PDF report"}
            </button>
          )}
        </div>
      </header>

      {error && <p className="dash-error" role="alert">{error} <button type="button" className="plain" onClick={loadAccount}>Try again</button></p>}

      {account && !assets.length && !sample && (
        <section className="dash-empty paper">
          <p className="kicker">Nothing remembered yet</p>
          <h2>Your memory is empty.</h2>
          <p>Connect your coding agent and ask it to scan an asset you own. Every finding, retest and decision lands here, with a VAPT report you can download.</p>
          <div className="dash-empty-actions">
            <ConnectAgent className="connect-cta" url={account.mcp_url} />
            <button type="button" className="dash-ghost dark" onClick={() => setPicked(SAMPLE)}>Explore a sample assessment</button>
          </div>
        </section>
      )}

      {sample && (
        <p className="sample-note">
          <strong>Sample data.</strong> The demo shop, assessed by the real code across four releases. Connect your agent to see your own assets here.
        </p>
      )}

      {(picked || assets.length > 0) && (
        <>
          <div className="dash-tabs" role="tablist" aria-label="Dashboard" ref={tabs} onKeyDown={onKey}>
            {TABS.map(([id, text]) => (
              <button
                key={id} id={`tab-${id}`} type="button" role="tab"
                aria-selected={tab === id} aria-controls="dash-panel" tabIndex={tab === id ? 0 : -1}
                onClick={() => show(id)}
              >
                {text}
                {id === "findings" && data && <span className="count">{data.findings.length}</span>}
              </button>
            ))}
          </div>

          <section key={tab} id="dash-panel" className="dash-panel" role="tabpanel" aria-labelledby={`tab-${tab}`}>
            {loading && <p className="muted">Reading memory…</p>}
            {tab === "assets" && account && (
              <AssetsTab account={account} picked={picked} onPick={(space) => { setPicked(space); show("overview"); }} onGone={loadAccount} />
            )}
            {tab === "activity" && account && <ActivityTab account={account} data={data} />}
            {data && tab === "overview" && <OverviewTab data={data} onOpen={(id) => { setFocus(id); show("findings"); }} onTab={show} />}
            {data && tab === "findings" && <FindingsTab data={data} focus={focus} setFocus={setFocus} />}
            {data && tab === "retests" && <RetestsTab data={data} onOpen={(id) => { setFocus(id); show("findings"); }} />}
            {data && tab === "surface" && <SurfaceTab data={data} onOpen={(id) => { setFocus(id); show("findings"); }} />}
            {data && tab === "reports" && <ReportsTab data={data} base={picked === SAMPLE ? "sample" : `assets/${picked}`} issued={issued} engagement={engagement} onSign={sign} making={making} onDownload={report} />}
          </section>
        </>
      )}
    </div>
  );
}
