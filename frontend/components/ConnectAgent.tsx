"use client";

import { useEffect, useId, useRef, useState } from "react";

import { MCP_URL } from "@/lib/site";
import { type AgentId, AgentLogo } from "./icons";

type Client = {
  id: AgentId;
  name: string;
  hint: string;
  add: string[];
  code: string;
  signIn: string[];
  oneClick?: { label: string; href: string };
};

function clients(url: string): Client[] {
  const vscode = JSON.stringify({ name: "security-valley", type: "http", url });
  return [
    {
      id: "claude-code", name: "Claude Code", hint: "One command",
      code: `claude mcp add --transport http security-valley ${url}`,
      add: ["Run this in a terminal, in the project you work on."],
      signIn: ["In Claude Code, type /mcp.", "Choose security-valley, then Authenticate.", "Sign in in the browser and allow access. Claude Code connects by itself."],
    },
    {
      id: "claude-app", name: "Claude app", hint: "claude.ai and Desktop",
      code: url,
      add: ["Open Settings, then Connectors, and choose Add custom connector.", "Name it Security Valley and paste this URL."],
      signIn: ["Choose Connect next to Security Valley.", "Sign in in the window that opens and allow access."],
    },
    {
      id: "cursor", name: "Cursor", hint: "One click",
      code: `// ~/.cursor/mcp.json\n{\n  "mcpServers": {\n    "security-valley": { "url": "${url}" }\n  }\n}`,
      oneClick: { label: "Add to Cursor", href: `cursor://anysphere.cursor-deeplink/mcp/install?name=security-valley&config=${btoa(JSON.stringify({ url }))}` },
      add: ["Press Add to Cursor and confirm in Cursor.", "Or paste this into ~/.cursor/mcp.json."],
      signIn: ["Open Cursor Settings, then MCP.", "Choose Connect next to security-valley.", "Sign in in the browser and allow access."],
    },
    {
      id: "vscode", name: "VS Code", hint: "One click",
      code: `code --add-mcp '${vscode}'`,
      oneClick: { label: "Add to VS Code", href: `vscode:mcp/install?${encodeURIComponent(vscode)}` },
      add: ["Press Add to VS Code and choose Install.", "Or run this in a terminal."],
      signIn: ["Start security-valley from the MCP servers list in Copilot Chat.", "Sign in when VS Code asks, then allow access."],
    },
    {
      id: "codex", name: "Codex", hint: "config.toml",
      code: `# ~/.codex/config.toml\n[mcp_servers.security-valley]\nurl = "${url}"`,
      add: ["Add these lines to ~/.codex/config.toml."],
      signIn: ["Run codex mcp login security-valley.", "Sign in in the browser and allow access."],
    },
    {
      id: "windsurf", name: "Windsurf", hint: "mcp_config.json",
      code: `// ~/.codeium/windsurf/mcp_config.json\n{\n  "mcpServers": {\n    "security-valley": { "serverUrl": "${url}" }\n  }\n}`,
      add: ["Add this to mcp_config.json, then refresh the MCP list."],
      signIn: ["Sign in in the browser when Windsurf asks, then allow access."],
    },
    {
      id: "other", name: "Other agents", hint: "Any MCP client",
      code: url,
      add: ["Add a remote MCP server with this URL. It speaks Streamable HTTP."],
      signIn: ["Sign-in is standard MCP OAuth: your agent opens the browser for you."],
    },
    {
      id: "cli", name: "Terminal CLI", hint: "Scans and reports",
      code: "pip install ./cli   # from a clone of the repository\nsecurityvalley login",
      add: ["Install the CLI from a clone of the repository."],
      signIn: ["securityvalley login opens the browser. Sign in with the same account.", "Then: securityvalley memory report -t URL -o report.pdf"],
    },
  ];
}

const PROMPT = "Use Security Valley to assess https://staging.example.com, which I own. Start with scan, record what you confirm, and finish with report_findings.";
const STEPS = ["Pick your agent", "Add Security Valley", "Sign in", "Start testing"];

export function Copy({ text, label = "Copy" }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      className={`copy${done ? " done" : ""}`}
      onClick={() => navigator.clipboard.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1600); })}
    >
      {done ? "Copied ✓" : label}
    </button>
  );
}

/** A four-step guide: pick an agent, add the server, sign in, ask for a first assessment. */
export function ConnectPanel({ url = MCP_URL, onDone }: { url?: string; onDone?: () => void }) {
  const all = clients(url);
  const [step, setStep] = useState(0);
  const [picked, setPicked] = useState<number | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const id = useId();
  const client = picked === null ? null : all[picked];

  // Moving to a new step moves focus to its heading, so screen readers hear where they are.
  useEffect(() => { if (step) heading.current?.focus(); }, [step]);

  const go = (next: number) => setStep(Math.max(0, Math.min(STEPS.length, next)));

  return (
    <div className="wizard">
      <ol className="progress" aria-label="Steps">
        {STEPS.map((name, i) => (
          <li key={name} className={i < step ? "done" : i === step ? "now" : ""} aria-current={i === step ? "step" : undefined}>
            <span className="num">{i < step ? "✓" : i + 1}</span>
            <span className="name">{name}</span>
          </li>
        ))}
      </ol>
      <div className="bar-track" aria-hidden="true"><span style={{ width: `${(Math.min(step, STEPS.length - 1) / (STEPS.length - 1)) * 100}%` }} /></div>

      <div className="stage" key={step}>
        {step === 0 && (
          <>
            <h3 id={`${id}-h`}>Which agent do you use?</h3>
            <div className="agents" role="radiogroup" aria-labelledby={`${id}-h`}>
              {all.map((c, i) => (
                <button
                  key={c.name}
                  type="button"
                  role="radio"
                  aria-checked={picked === i}
                  className="agent"
                  onClick={() => { setPicked(i); setStep(1); }}
                >
                  <span className={`badge badge-${c.id}`} aria-hidden="true"><AgentLogo id={c.id} /></span>
                  <span className="agent-name">{c.name}</span>
                  <span className="agent-hint">{c.hint}</span>
                </button>
              ))}
            </div>
          </>
        )}

        {step === 1 && client && (
          <>
            <h3 ref={heading} tabIndex={-1}>Add Security Valley to {client.name}</h3>
            {client.oneClick && (
              <a className="one-click" href={client.oneClick.href}>
                <span className="spark" aria-hidden="true" />{client.oneClick.label}<span aria-hidden="true"> →</span>
              </a>
            )}
            <ol className="steps">{client.add.map((s) => <li key={s}>{s}</li>)}</ol>
            <div className="code-box"><pre tabIndex={0}><code>{client.code}</code></pre><Copy text={client.code} /></div>
          </>
        )}

        {step === 2 && client && (
          <>
            <h3 ref={heading} tabIndex={-1}>Sign in from {client.name}</h3>
            <div className="signin-preview" aria-hidden="true">
              <div className="mini-bar"><i /><i /><i /><span>Sign in to Security Valley</span></div>
              <div className="mini-body">
                <span className="mini-field" />
                <span className="mini-field" />
                <span className="mini-allow">Allow access</span>
              </div>
            </div>
            <ol className="steps">{client.signIn.map((s) => <li key={s}>{s}</li>)}</ol>
            <p className="muted small">Use the same email and password as this website. Your memory stays yours alone.</p>
          </>
        )}

        {step === 3 && (
          <>
            <h3 ref={heading} tabIndex={-1}>Now ask your agent</h3>
            <p>Paste this into {client?.name ?? "your agent"}, with an address you own instead of the example.</p>
            <div className="code-box"><pre tabIndex={0}><code>{PROMPT}</code></pre><Copy text={PROMPT} /></div>
            <p className="muted small">Only test what you own or have written permission to test.</p>
          </>
        )}

        {step === 4 && (
          <div className="finish" role="status">
            <span className="tick" aria-hidden="true">✓</span>
            <h3 ref={heading} tabIndex={-1}>You&apos;re connected</h3>
            <p>Every finding your agent confirms lands in your memory. Download the analyst report from <a href="/dashboard">Your assets</a>.</p>
          </div>
        )}
      </div>

      <div className="wizard-nav">
        {step > 0 && step < 4 && <button type="button" className="back" onClick={() => go(step - 1)}>← Back</button>}
        <span className="url-chip" title={url}>
          <span className="live" aria-hidden="true" /> <code>{url.replace(/^https:\/\//, "")}</code> <Copy text={url} label="Copy URL" />
        </span>
        {step > 0 && step < 3 && <button type="button" className="next" onClick={() => go(step + 1)}>{step === 1 ? "I added it" : "I'm signed in"} →</button>}
        {step === 3 && <button type="button" className="next" onClick={() => go(4)}>Done →</button>}
        {step === 4 && (
          <>
            <button type="button" className="back" onClick={() => { setPicked(null); setStep(0); }}>Connect another agent</button>
            {onDone && <button type="button" className="next" onClick={onDone}>Close</button>}
          </>
        )}
      </div>
    </div>
  );
}

/** The eye-catching button that opens the guide in a dialog. */
export default function ConnectAgent({ className = "connect-cta", label = "Connect your agent", url }: { className?: string; label?: string; url?: string }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (open && !element.open) element.showModal();
    if (!open && element.open) element.close();
  }, [open]);

  return (
    <>
      <button type="button" className={className} aria-haspopup="dialog" onClick={() => setOpen(true)}>
        <span className="cta-dot" aria-hidden="true" />
        <span>{label}</span>
        <span className="cta-arrow" aria-hidden="true">→</span>
      </button>
      <dialog
        ref={dialog}
        className="connect-dialog"
        aria-labelledby="connect-title"
        onClose={() => setOpen(false)}
        onClick={(event) => { if (event.target === dialog.current) setOpen(false); }}
      >
        {open && (
          <div className="dialog-inner">
            <header>
              <div>
                <p className="kicker">60 seconds · no install for most agents</p>
                <h2 id="connect-title">Connect your coding agent</h2>
              </div>
              <button type="button" className="close" aria-label="Close" onClick={() => setOpen(false)}>×</button>
            </header>
            <ConnectPanel url={url} onDone={() => setOpen(false)} />
          </div>
        )}
      </dialog>
    </>
  );
}
