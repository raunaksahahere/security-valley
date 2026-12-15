import Link from "next/link";
import Card from "@/components/Card";
import ConnectAgent, { Copy } from "@/components/ConnectAgent";
import { MCP_URL } from "@/lib/site";
import Demo from "@/components/Demo";
import Hero from "@/components/Hero";
import { Mark } from "@/components/icons";
import Nav from "@/components/Nav";
import SectionHead from "@/components/SectionHead";

const TOOLS = [
  ["scan", "The task for your agent: scope, rules and everything already known"],
  ["playbooks · playbook", "Tested probe sequences, one aimed at the endpoint you choose"],
  ["retest", "Every remembered proof, for your agent to replay"],
  ["record_finding · record_dead_end · record_retest", "What your agent learned, saved to your memory"],
  ["recall · ask", "What is known about an asset, or an answer drawn only from memory"],
  ["decide · set_finding_status · correct", "Your team's decisions, accepted risks and corrections"],
  ["report_findings", "The analyst report: every finding with its proof, checks and history"],
  ["forget · history · list_assets", "Erase an asset, see what happened, list your assets"],
];

const COMMANDS = [
  ["securityvalley login", "Sign in with the same account as the website"],
  ["securityvalley scan -t URL", "Recall the asset, then assess it with AI agents"],
  ["securityvalley retest -t URL", "Replay every remembered proof"],
  ["securityvalley memory show -t URL", "Findings, dead ends and decisions"],
  ['securityvalley memory ask -t URL "..."', "An answer drawn only from memory"],
  ['securityvalley memory accept -t URL ID --reason "..."', "Mark a finding as accepted risk"],
  ['securityvalley memory correct -t URL ID "..."', "Replace something that is wrong"],
  ["securityvalley memory report -t URL -o report.pdf", "The analyst report, as PDF, Markdown or JSON"],
  ["securityvalley memory forget -t URL --yes", "Erase everything about an asset"],
];

const INSTALL = `# Claude Code: add the server, then type /mcp and sign in
claude mcp add --transport http security-valley ${MCP_URL}

# Or the CLI, which runs full scans in a Docker sandbox
git clone https://github.com/raunaksahahere/security-valley
cd security-valley && python3 -m venv .venv && source .venv/bin/activate
pip install ./cli
securityvalley login
securityvalley scan -t https://staging.example.com`;

export default function Page() {
  return (
    <>
      <Nav />
      <main>
        <Hero />

        <section id="demo" className="wrap">
          <SectionHead title="Ship three releases of a shop">
            <p>Release 1 has a search injection. Release 2 fixes it. Release 3 brings it back. Assess each one, close this tab in between if you like, and see what is recalled.</p>
          </SectionHead>
          <Demo />
          <p className="note">This page runs Security Valley&apos;s own memory code against a real, deliberately vulnerable shop. Only the choice of what to try is scripted here. With the MCP server or the CLI, an AI agent makes it. What you do here is kept apart from everyone else&apos;s, and you can erase it. Please do not enter personal data.</p>
        </section>

        <section id="changes" className="paper panel">
          <SectionHead title="What memory changes" />
          <ul className="cards">
            <Card number="01" art="/art-regression.svg" title="A fixed bug that returns is called a regression">
              Each confirmed finding keeps a replayable proof. <code>securityvalley retest</code> runs them all again without an LLM.
            </Card>
            <Card number="02" art="/art-dead-end.svg" title="Dead ends stay dead">
              What was tried, why it failed and what would make it worth trying again. The agent reads this before it starts.
            </Card>
            <Card number="03" art="/art-decision.svg" title="Your decisions hold">
              Accept a risk once, with a reason, and it is not reported again. You can correct or erase anything.
            </Card>
          </ul>
        </section>

        <section id="commands" className="wrap">
          <SectionHead title="Tools and commands">
            <p>Your coding agent gets these tools from the MCP server. It sends every request to your asset itself, and Security Valley keeps the memory.</p>
          </SectionHead>
          <table>
            <tbody>
              {TOOLS.map(([tool, meaning]) => (
                <tr key={tool}><th scope="row"><code>{tool}</code></th><td>{meaning}</td></tr>
              ))}
            </tbody>
          </table>
          <h3 className="sub">The CLI</h3>
          <table>
            <tbody>
              {COMMANDS.map(([command, meaning]) => (
                <tr key={command}><th scope="row"><code>{command}</code></th><td>{meaning}</td></tr>
              ))}
            </tbody>
          </table>
        </section>

        <section id="install" className="panel lime">
          <div className="install-copy">
            <h2>Connect</h2>
            <p>Add the MCP server to your coding agent and sign in with an email and a password. Your memory lives in Geniffy, apart from everyone else&apos;s. A full scan with the CLI also needs Python 3.12, Docker and an LLM key.</p>
            <p>Only test systems you own or have written permission to test.</p>
            <ConnectAgent label="Connect your agent now" />
            <p className="cta-steps" aria-label="Four steps, about a minute">
              <span>1 Pick your agent</span><span>2 Add the server</span><span>3 Sign in</span><span>4 Start testing</span>
            </p>
          </div>
          <div className="install-code">
            <pre tabIndex={0} aria-label="Install commands"><code>{INSTALL}</code></pre>
            <Copy text={INSTALL} label="Copy all" />
          </div>
        </section>
      </main>

      <footer className="wrap">
        <Link href="/" className="brand"><Mark /><span className="wordmark">Security <b>Valley</b></span></Link>
        <p>Built for Buildathon 2026 by Studio1, with memory by <a href="https://geniffy.com">Geniffy</a> and sign-in by <a href="https://clerk.com">Clerk</a>. <a href="https://github.com/raunaksahahere/security-valley">Source on GitHub</a>.</p>
      </footer>
    </>
  );
}
