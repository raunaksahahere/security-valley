import Link from "next/link";
import Card from "@/components/Card";
import Demo from "@/components/Demo";
import Hero from "@/components/Hero";
import { Mark } from "@/components/icons";
import Nav from "@/components/Nav";
import SectionHead from "@/components/SectionHead";

const COMMANDS = [
  ["securityvalley scan -t URL", "Recall the asset, then assess it with AI agents"],
  ["securityvalley retest -t URL", "Replay every remembered proof"],
  ["securityvalley memory show -t URL", "Findings, dead ends and decisions"],
  ['securityvalley memory ask -t URL "..."', "An answer drawn only from memory"],
  ['securityvalley memory accept -t URL ID --reason "..."', "Mark a finding as accepted risk"],
  ['securityvalley memory correct -t URL ID "..."', "Replace something that is wrong"],
  ["securityvalley memory forget -t URL --yes", "Erase everything about an asset"],
];

const INSTALL = `git clone https://github.com/raunaksahahere/security-valley
cd security-valley
python3 -m venv .venv && source .venv/bin/activate
pip install ./cli
export GENIFFY_API_KEY="..."
export SECURITYVALLEY_LLM="anthropic/claude-sonnet-5-5"
export LLM_API_KEY="..."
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
          <p className="note">This page runs the CLI&apos;s own memory code against a real, deliberately vulnerable shop. Only the choice of what to try is scripted here. In the CLI, an LLM agent makes it. Your session is separate from everyone else&apos;s and is erased after a day. Please do not enter personal data.</p>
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
          <SectionHead title="Commands" />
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
            <h2>Install</h2>
            <p>You need Python 3.12, Docker, a <a href="https://geniffy.com/app/keys">Geniffy key</a> and a key for your LLM provider.</p>
            <p>Only test systems you own or have written permission to test.</p>
          </div>
          <pre tabIndex={0} aria-label="Install commands"><code>{INSTALL}</code></pre>
        </section>
      </main>

      <footer className="wrap">
        <Link href="/" className="brand"><Mark />Security Valley</Link>
        <p>Built for Buildathon 2026 by Studio1, with memory by <a href="https://geniffy.com">Geniffy</a>.</p>
      </footer>
    </>
  );
}
