"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useApi, useDownload, type Account } from "@/lib/api";
import {
  CVSS_RANGE, FIX_WINDOW, SEVERITIES, cvssText, day, isOpen, label, when,
  type Finding, type IssuedReport, type Report, type Severity, type Status,
} from "@/lib/report";
import { Copy } from "../ConnectAgent";
import type { Tab } from "../Dashboard";

export type Engagement = { client: string; prepared_by: string; reviewed_by: string };
type Open = (id: string) => void;

export function Sev({ s }: { s: Severity }) {
  return <span className={`sev sev-${s}`}>{s}</span>;
}

export function Stat({ s }: { s: Status }) {
  return <span className={`stat stat-${s}`}>{label(s)}</span>;
}

/* Overview */

export function OverviewTab({ data, onOpen, onTab }: { data: Report; onOpen: Open; onTab: (t: Tab) => void }) {
  const open = data.findings.filter(isOpen);
  const regressed = data.findings.filter((f) => f.status === "regressed");
  const bySeverity = SEVERITIES.map((s) => [s, open.filter((f) => f.severity === s).length] as const);
  const kpis = [
    ["Unresolved", open.length, "open or regressed"],
    ["Regressions caught", regressed.length, "fixed, then back"],
    ["Verified fixes", data.summary.totals.fixed, "proof no longer works"],
    ["Replays, no AI", data.scope.replays, "securityvalley retest"],
    ["Dead ends kept", data.dead_ends.length, "never tested twice"],
    ["Accepted risks", data.summary.totals.accepted_risk, "left alone by later runs"],
  ] as const;
  const rating = data.summary.overall_risk.split(" ")[0].toLowerCase();

  return (
    <div className="ov">
      <article className={`posture paper rate-${rating}`}>
        <p className="kicker">Risk posture</p>
        <h2>{data.summary.overall_risk}</h2>
        <p>{data.summary.posture}</p>
        {open.length > 0 ? (
          <div className="sevbar" role="img" aria-label={bySeverity.map(([s, n]) => `${n} ${s}`).join(", ")}>
            {bySeverity.filter(([, n]) => n).map(([s, n]) => <span key={s} className={`seg sev-${s}`} style={{ flexGrow: n }}>{n}</span>)}
          </div>
        ) : <p className="good-note">Nothing left to fix.</p>}
        <ul className="legend">
          {bySeverity.map(([s, n]) => (
            <li key={s}><i className={`swatch sev-${s}`} /> <b>{n}</b> {s} <span>CVSS {CVSS_RANGE[s]}</span></li>
          ))}
        </ul>
      </article>

      <div className="kpis">
        {kpis.map(([name, value, note]) => (
          <div key={name} className="kpi">
            <strong>{value}</strong>
            <span>{name}</span>
            <small>{note}</small>
          </div>
        ))}
      </div>

      {regressed.map((f) => (
        <article key={f.id} className="alert lime">
          <p className="kicker dark">Regression caught</p>
          <h3>{f.title} came back.</h3>
          <p>
            Fixed on {day(f.history.findLast((e) => e.status === "fixed")?.at ?? null)} and confirmed again on{" "}
            {day(f.history.find((e) => e.status === "regressed")?.at ?? null)} by a replay of its saved proof. The fix was lost.
          </p>
          <button type="button" className="dash-primary ink" onClick={() => onOpen(f.id)}>See {f.ref}</button>
        </article>
      ))}

      <article className="tile fix-first">
        <header><h3>Fix first</h3><button type="button" className="link" onClick={() => onTab("findings")}>All findings →</button></header>
        {!open.length && <p className="muted">No unresolved findings.</p>}
        <ol>
          {open.slice(0, 5).map((f) => (
            <li key={f.id}>
              <button type="button" onClick={() => onOpen(f.id)}>
                <span className="ref">{f.ref}</span>
                <span className="what"><b>{f.title}</b><code>{f.endpoint}</code></span>
                <Sev s={f.severity} />
                <span className="cv">{cvssText(f)}</span>
                <span className="due">fix in {f.fix_window}</span>
              </button>
            </li>
          ))}
        </ol>
      </article>

      <article className="tile sla">
        <h3>Remediation windows</h3>
        <ul>
          {SEVERITIES.map((s) => {
            const n = open.filter((f) => f.severity === s).length;
            return (
              <li key={s} className={n ? "due" : ""}>
                <Sev s={s} /> <span>{FIX_WINDOW[s]}</span> <b>{n ? `${n} to fix` : "clear"}</b>
              </li>
            );
          })}
        </ul>
      </article>

      <article className="tile coverage">
        <h3>Coverage</h3>
        <dl>
          <div><dt>Endpoints examined</dt><dd>{data.scope.endpoints.length}</dd></div>
          <div><dt>Held up under test</dt><dd>{data.dead_ends.length}</dd></div>
          <div><dt>Team rules</dt><dd>{data.decisions.length}</dd></div>
          <div><dt>Testing window</dt><dd>{day(data.period.first)} – {day(data.period.last)}</dd></div>
        </dl>
        <button type="button" className="link" onClick={() => onTab("surface")}>Attack surface →</button>
      </article>
    </div>
  );
}

/* Findings */

export function FindingsTab({ data, focus, setFocus }: { data: Report; focus: string | null; setFocus: (id: string | null) => void }) {
  const [sev, setSev] = useState<Severity | "all">("all");
  const [status, setStatus] = useState<"all" | "unresolved" | Status>("all");
  const [query, setQuery] = useState("");
  const list = useRef<HTMLOListElement>(null);

  useEffect(() => {
    if (focus) list.current?.querySelector(`[data-id="${focus}"]`)?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [focus]);

  const shown = data.findings.filter((f) =>
    (sev === "all" || f.severity === sev)
    && (status === "all" || (status === "unresolved" ? isOpen(f) : f.status === status))
    && `${f.ref} ${f.title} ${f.endpoint} ${f.category} ${f.cwe}`.toLowerCase().includes(query.toLowerCase()),
  );
  const statuses = [...new Set(data.findings.map((f) => f.status))];

  return (
    <div>
      <div className="filters">
        <div className="chips" role="group" aria-label="Severity">
          {(["all", ...SEVERITIES] as const).map((s) => (
            <button key={s} type="button" aria-pressed={sev === s} onClick={() => setSev(s)}>
              {s === "all" ? "All" : s} {s !== "all" && <span>{data.findings.filter((f) => f.severity === s).length}</span>}
            </button>
          ))}
        </div>
        <select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value as typeof status)}>
          <option value="all">Any status</option>
          <option value="unresolved">Unresolved</option>
          {statuses.map((s) => <option key={s} value={s}>{label(s)}</option>)}
        </select>
        <input type="search" placeholder="Search title, endpoint, CWE…" aria-label="Search findings" value={query} onChange={(e) => setQuery(e.target.value)} />
      </div>

      <div className="frow fhead" aria-hidden="true">
        <span>Ref</span><span>Finding</span><span>Severity</span><span>CVSS</span><span>Status</span><span>Last retest</span>
      </div>
      {!shown.length && <p className="muted pad">No findings match.</p>}
      <ol className="flist" ref={list}>
        {shown.map((f) => {
          const expanded = focus === f.id;
          return (
            <li key={f.id} data-id={f.id} className={expanded ? "expanded" : ""}>
              <button type="button" className="frow" aria-expanded={expanded} onClick={() => setFocus(expanded ? null : f.id)}>
                <span className="ref">{f.ref}</span>
                <span className="what"><b>{f.title}</b><code>{f.endpoint || "endpoint not recorded"}</code></span>
                <span><Sev s={f.severity} /></span>
                <span className="cv">{cvssText(f)}</span>
                <span><Stat s={f.status} /></span>
                <span className="muted small">{f.retest_outcome}</span>
              </button>
              {expanded && <FindingDetail f={f} />}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function FindingDetail({ f }: { f: Finding }) {
  const facts = [
    ["ID", f.id],
    ["Severity / CVSS", `${f.severity} · ${f.cvss.score !== null ? `${f.cvss.score.toFixed(1)} (${f.cvss.rating})` : `range ${f.cvss.range}`}`],
    ["CVSS vector", f.cvss.vector ?? "not recorded"],
    ["Classification", [f.cwe, f.owasp].filter(Boolean).join(" · ") || "not mapped"],
    ["Fix within", f.fix_window ?? "not applicable"],
    ["Last change", `${when(f.last_changed)} · ${f.last_checked_by}`],
  ];
  return (
    <div className="fdetail paper">
      <dl className="facts">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
      <div className="fcols">
        <div>
          <h4>Description and root cause</h4>
          <p className="prose">{f.details || <i>Not recorded.</i>}</p>
          <h4>Impact</h4>
          <p className="prose">{f.impact || <i>Not recorded.</i>}</p>
          <h4>Remediation</h4>
          {f.remediation ? <pre className="code-light">{f.remediation}</pre> : <p><i>Not recorded.</i></p>}
        </div>
        <div>
          <h4>Steps to reproduce</h4>
          {f.proof ? (
            <>
              <ol className="steps">{f.proof.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
              {f.proof.curl && (
                <div className="curl"><pre>{f.proof.curl}</pre><Copy text={f.proof.curl} /></div>
              )}
              <h4>Verification</h4>
              <p className="prose">{f.proof.fixed_when}</p>
            </>
          ) : <p><i>No replayable proof was saved.</i></p>}
          <h4>Status history</h4>
          <ol className="timeline">
            {f.history.map((e, i) => (
              <li key={i} className={`t-${e.status}`}>
                <span className="when">{when(e.at)}</span>
                <span><Stat s={e.status} /> <span className="muted">{e.by}</span></span>
                {e.note && <span className="note">{e.note}</span>}
              </li>
            ))}
          </ol>
        </div>
      </div>
    </div>
  );
}

/* Retests */

function lifecycle(f: Finding) {
  const steps: { status: Status; at: string; times: number }[] = [];
  for (const e of f.history) {
    const last = steps.at(-1);
    if (last && last.status === e.status) last.times += 1;
    else steps.push({ status: e.status, at: e.at, times: 1 });
  }
  return steps;
}

export function RetestsTab({ data, onOpen }: { data: Report; onOpen: Open }) {
  const command = `securityvalley retest -t ${data.asset.base_url ?? data.asset.identity}`;
  const replayable = data.findings.filter((f) => f.replayable && f.status !== "accepted_risk" && f.status !== "false_positive");
  return (
    <div className="rt">
      <article className="tile rt-run">
        <div>
          <p className="kicker">Release gate</p>
          <h3>Replay every saved proof, with no AI.</h3>
          <p className="muted">{replayable.length} of {data.findings.length} findings can be re-tested automatically. Run it before each release, or ask your agent to call <code>retest</code>. A fixed bug that comes back is marked regressed.</p>
        </div>
        <div className="curl dark"><pre>{command}</pre><Copy text={command} /></div>
      </article>

      <h3 className="sec">Finding lifecycles</h3>
      <ol className="life">
        {data.findings.map((f) => (
          <li key={f.id}>
            <button type="button" className="life-name" onClick={() => onOpen(f.id)}>
              <span className="ref">{f.ref}</span> {f.title}
            </button>
            <ol className="track">
              {lifecycle(f).map((s, i) => (
                <li key={i} className={`t-${s.status}`}>
                  <span className="pin" />
                  <b>{label(s.status)}{s.times > 1 && <span className="times"> ×{s.times}</span>}</b>
                  <small>{day(s.at)}</small>
                </li>
              ))}
            </ol>
          </li>
        ))}
      </ol>

      <h3 className="sec">Retest tracker</h3>
      <div className="table-wrap">
        <table className="dtable">
          <thead><tr><th>Ref</th><th>Status</th><th>Retest outcome</th><th>Next step</th></tr></thead>
          <tbody>
            {data.findings.map((f) => (
              <tr key={f.id}><td className="ref">{f.ref}</td><td><Stat s={f.status} /></td><td>{f.retest_outcome}</td><td>{f.next_step}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/* Attack surface */

export function SurfaceTab({ data, onOpen }: { data: Report; onOpen: Open }) {
  const rows = data.scope.endpoints.map((endpoint) => {
    const found = data.findings.filter((f) => f.endpoint === endpoint);
    const held = data.dead_ends.filter((d) => d.area === endpoint);
    const [method, ...rest] = endpoint.split(" ");
    const http = /^[A-Z]+$/.test(method) && rest.length;
    return { endpoint, found, held, method: http ? method : "", path: http ? rest.join(" ") : endpoint };
  });
  return (
    <div className="surface">
      <p className="muted lead-in">Every endpoint the assessments touched on <code>{data.asset.base_url ?? data.asset.identity}</code>, and what memory knows about it.</p>
      <ul className="ep-grid">
        {rows.map((r) => {
          const worst = r.found.find((f) => isOpen(f)) ?? r.found[0];
          const state = r.found.some(isOpen) ? "vuln" : r.found.length ? "settled" : "held";
          return (
            <li key={r.endpoint} className={`ep ep-${state}`}>
              <div className="ep-top">{r.method && <span className="verb">{r.method}</span>}<code>{r.path}</code></div>
              {r.found.map((f) => (
                <button key={f.id} type="button" className="ep-find" onClick={() => onOpen(f.id)}>
                  <Sev s={f.severity} /> <span>{f.ref} · {f.title}</span> <Stat s={f.status} />
                </button>
              ))}
              {r.held.map((d) => <p key={d.id} className="ep-held"><b>Held up:</b> {d.attempted}. <span>{d.reason}</span></p>)}
              <p className="ep-state">{state === "vuln" ? `Vulnerable · ${worst?.severity}` : state === "settled" ? "Settled by the team" : "Tested, nothing found"}</p>
            </li>
          );
        })}
      </ul>

      <div className="two">
        <article className="tile">
          <h3>Rules set by the team</h3>
          {!data.decisions.length && <p className="muted">No team decisions yet.</p>}
          <ul className="plainlist">
            {data.decisions.map((d) => <li key={d.id}><small>{day(d.at)}</small>{d.text}</li>)}
          </ul>
        </article>
        <article className="tile">
          <h3>Dead ends</h3>
          {!data.dead_ends.length && <p className="muted">No dead ends yet.</p>}
          <ul className="plainlist">
            {data.dead_ends.map((d) => (
              <li key={d.id}><small>{d.area}</small>{d.attempted}. <span className="muted">Retry when {d.retry_when || "something changes"}.</span></li>
            ))}
          </ul>
        </article>
      </div>
    </div>
  );
}

/* Reports */

const SECTIONS = [
  "Document control and classification",
  "Executive summary with CVSS ranges",
  "Scope, rules of engagement and method",
  "Risk rating and findings index (CWE, OWASP)",
  "Finding cards: impact, steps, fix, verification",
  "Remediation roadmap and retest tracker",
  "Tested and not vulnerable",
  "Assessment history and appendices",
];

export function ReportsTab({ data, base, issued, engagement, onSign, making, onDownload }: {
  data: Report; base: string; issued: number; engagement: Engagement; onSign: (e: Engagement) => void; making: string;
  onDownload: (format: "pdf" | "markdown" | "json") => void;
}) {
  const fields = [
    ["client", "Client or organisation", "Para Shop Ltd"],
    ["prepared_by", "Prepared by", "Your name"],
    ["reviewed_by", "Reviewed by", "Reviewer, if any"],
  ] as const;
  const formats = [
    ["pdf", "PDF", "The VAPT deliverable to share"],
    ["markdown", "Markdown", "For a repo, wiki or ticket"],
    ["json", "JSON", "For other tools and pipelines"],
  ] as const;
  return (
    <div className="reports">
      <article className="paper rep-main">
        <p className="kicker">VAPT report</p>
        <h2>Download the assessment report</h2>
        <p>Built from memory at the moment you download it. Every line comes from what was recorded: a CVSS score only from a recorded vector, otherwise its severity&apos;s range.</p>
        <form className="sign" onSubmit={(e) => e.preventDefault()}>
          {fields.map(([key, name, hint]) => (
            <label key={key}>
              <span>{name}</span>
              <input value={engagement[key]} maxLength={120} placeholder={hint} onChange={(e) => onSign({ ...engagement, [key]: e.target.value })} />
            </label>
          ))}
        </form>
        <div className="formats">
          {formats.map(([format, name, note]) => (
            <button key={format} type="button" className={`fmt${format === "pdf" ? " main" : ""}`} disabled={!!making} onClick={() => onDownload(format)}>
              <b>{making === format ? "Writing…" : name}</b>
              <small>{note}</small>
            </button>
          ))}
        </div>
      </article>
      <aside className="tile rep-side">
        <h3>This version</h3>
        <dl className="facts single">
          <div><dt>Document ID</dt><dd>{data.document_id}</dd></div>
          <div><dt>Testing window</dt><dd>{day(data.period.first)} – {day(data.period.last)}</dd></div>
          <div><dt>Findings</dt><dd>{data.findings.length} ({data.findings.filter(isOpen).length} unresolved)</dd></div>
          <div><dt>Content SHA-256</dt><dd className="hash">{data.content_sha256}</dd></div>
        </dl>
        <p className="muted small">The hash changes whenever the records do, so two reports with the same hash hold the same findings.</p>
        <h3>What&apos;s inside</h3>
        <ol className="inside">{SECTIONS.map((s) => <li key={s}>{s}</li>)}</ol>
      </aside>
      <ReportHistory base={base} issued={issued} />
    </div>
  );
}

const AGAIN = [["pdf", "PDF"], ["markdown", "MD"], ["json", "JSON"]] as const;

function ReportHistory({ base, issued }: { base: string; issued: number }) {
  const call = useApi();
  const download = useDownload();
  const [kept, setKept] = useState<IssuedReport[] | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [fetched, setFetched] = useState(0);

  useEffect(() => {
    let live = true;
    call<{ reports: IssuedReport[] }>(`${base}/reports`)
      .then((r) => { if (live) { setKept(r.reports); setError(""); } })
      .catch((e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [call, base, issued, fetched]);

  async function again(id: string, format: string) {
    setBusy(`${id}-${format}`);
    setError("");
    try { await download(`${base}/reports/${id}?format=${format}`); setFetched((n) => n + 1); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(""); }
  }

  return (
    <article className="tile rep-history">
      <header>
        <h3>Report history</h3>
        {kept && <span className="muted small">{kept.length} {kept.length === 1 ? "version" : "versions"}</span>}
      </header>
      <p className="muted small">Every version downloaded, kept exactly as it was. Download one again and you get that same document, whatever has changed since. The newest 50 per asset are kept.</p>
      {error && <p className="dash-error">{error}</p>}
      {kept === null && !error && <p className="muted">Loading…</p>}
      {kept?.length === 0 && <p className="muted pad">Nothing downloaded yet. Each report you download appears here.</p>}
      {!!kept?.length && (
        <div className="table-wrap">
          <table className="dtable hist">
            <thead><tr><th>Document</th><th>Made</th><th>Prepared for</th><th>Risk then</th><th>Findings</th><th>Downloaded</th><th><span className="sr-only">Download again</span></th></tr></thead>
            <tbody>
              {kept.map((r, i) => (
                <tr key={r.report_id}>
                  <td><code>{r.document_id}</code>{i === 0 && <span className="latest">Latest</span>}<small className="hash" title={r.content_sha256}>{r.content_sha256.slice(0, 16)}…</small></td>
                  <td>{when(r.generated_at)}</td>
                  <td>{r.client || <span className="muted">Not named</span>}{r.prepared_by && <small>by {r.prepared_by}</small>}</td>
                  <td>{r.overall_risk}</td>
                  <td>{r.findings}<small>{r.unresolved} unresolved</small></td>
                  <td>{r.downloads}×<small>{r.formats.map((f) => (f === "markdown" ? "MD" : f.toUpperCase())).join(", ")}</small></td>
                  <td className="acts">
                    {AGAIN.map(([format, name]) => (
                      <button key={format} type="button" className="mini" disabled={!!busy} aria-label={`Download ${r.document_id} again as ${name}`} onClick={() => again(r.report_id, format)}>
                        {busy === `${r.report_id}-${format}` ? "…" : name}
                      </button>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </article>
  );
}

/* Activity */

const ACTIONS: Record<string, string> = {
  scan: "Assessment started", recall: "Memory read", retest: "Proofs handed out", retest_result: "Re-tested",
  finding: "Finding saved", dead_end: "Dead end saved", decision: "Decision saved", status: "Status changed",
  correct: "Corrected", ask: "Question asked", forget: "Erased", report: "Report written",
};

export function ActivityTab({ account, data }: { account: Account; data: Report | null }) {
  const [kind, setKind] = useState("all");
  const kinds = useMemo(() => [...new Set(account.activity.map((e) => e.action))], [account]);
  const shown = account.activity.filter((e) => kind === "all" || e.action === kind);
  return (
    <div className="two activity">
      <article className="tile">
        <h3>Account activity</h3>
        <div className="chips small" role="group" aria-label="Filter activity">
          {["all", ...kinds].map((k) => (
            <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(k)}>{k === "all" ? "All" : ACTIONS[k] ?? k}</button>
          ))}
        </div>
        {!shown.length && <p className="muted">Nothing yet. What your agent, the CLI and this site do appears here.</p>}
        <ol className="feed">
          {shown.map((e, i) => (
            <li key={i}>
              <time dateTime={e.at}>{when(e.at)}</time>
              <b>{ACTIONS[e.action] ?? e.action}</b>{e.asset && <span className="muted"> · {e.asset}</span>}
              {e.summary && <p>{e.summary}</p>}
            </li>
          ))}
        </ol>
      </article>
      {data && (
        <article className="tile">
          <h3>Assessment history</h3>
          <p className="muted small">{data.asset.identity}, by day and by who did the work.</p>
          <ol className="feed">
            {data.history.map((h, i) => (
              <li key={i}><time>{day(h.day)}</time><b>{h.by}</b><p>{h.what}</p></li>
            ))}
          </ol>
        </article>
      )}
    </div>
  );
}

/* Assets */

export function AssetsTab({ account, picked, onPick, onGone }: { account: Account; picked: string; onPick: (space: string) => void; onGone: () => void }) {
  const call = useApi();
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  async function forget(space: string, identity: string) {
    if (!window.confirm(`Erase everything remembered about ${identity}? This cannot be undone.`)) return;
    setBusy(space);
    try { await call(`assets/${space}/forget`, {}); onGone(); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(""); }
  }

  return (
    <div>
      {error && <p className="dash-error">{error}</p>}
      <div className="table-wrap">
        <table className="dtable">
          <thead><tr><th>Asset</th><th>Type</th><th>First seen</th><th>Last used</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>
            {account.assets.map((a) => (
              <tr key={a.space} className={picked === a.space ? "on" : ""}>
                <td><code>{a.identity}</code></td><td>{label(a.kind)}</td><td>{day(a.first_seen)}</td><td>{when(a.last_used)}</td>
                <td className="acts">
                  <button type="button" className="mini" onClick={() => onPick(a.space)}>Open</button>
                  <button type="button" className="mini danger" disabled={busy === a.space} onClick={() => forget(a.space, a.identity)}>Erase</button>
                </td>
              </tr>
            ))}
            <tr className={picked === "sample" ? "on" : ""}>
              <td><code>Sample · demo shop</code></td><td>web application</td><td>—</td><td>—</td>
              <td className="acts"><button type="button" className="mini" onClick={() => onPick("sample")}>Open</button></td>
            </tr>
          </tbody>
        </table>
      </div>
      {!account.assets.length && <p className="muted pad">No assets of your own yet. Connect your agent and ask it to scan one you own.</p>}
    </div>
  );
}

