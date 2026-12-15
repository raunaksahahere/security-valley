<p align="center">
  <img src="https://www.buildathon.studio1hq.com/brand-kit/readme-banner.jpg" alt="Buildathon 2026 by Studio1" width="100%" />
</p>

<p align="center">
  <img src="frontend/public/logo-mark.svg" alt="Security Valley logo: a padlock made of two V's around a keyhole" width="120" />
</p>

<h1 align="center">Security Valley</h1>

<p align="center">AI pentesting that remembers every assessment, inside the coding agent you already use.</p>

<p align="center">
  <img src="https://img.shields.io/badge/Buildathon-2026-2f8cff?style=flat-square" alt="Buildathon 2026" />
  <img src="https://img.shields.io/badge/Problem%20statement-PS--06-f26a1b?style=flat-square" alt="Problem statement PS-06" />
  <img src="https://img.shields.io/badge/Memory-Geniffy-17b26a?style=flat-square" alt="Built with Geniffy" />
</p>

<p align="center">
  <a href="#demo">Demo</a> ·
  <a href="#the-problem">Problem</a> ·
  <a href="#how-geniffy-is-used">Geniffy</a> ·
  <a href="#run-it-locally">Run it</a> ·
  <a href="#built-during-the-buildathon">Earlier work</a>
</p>

---

## Demo

| | |
| --- | --- |
| Video (1½ minutes) | [Watch on YouTube](https://youtu.be/GgXokwj48A0) · [download the MP4](docs/demo.mp4) |
| Live site | [security-valley.vercel.app](https://security-valley.vercel.app) (sign in to try the demo) |
| MCP server | `https://security-valley-showcase.onrender.com/mcp` |
| Slides | [docs/slides.pdf](docs/slides.pdf) ([PowerPoint](docs/slides.pptx)) |
| Memory on vs off, Haiku vs Sonnet | raw runs in [docs/results/comparison.jsonl](docs/results/comparison.jsonl) |
| Problem statement | PS-06 · Open Innovation ([all statements](https://www.buildathon.studio1hq.com/problem-statements)) |

## The problem

Small product teams test their apps for security again and again, and every test starts from
zero. The scanner repeats attacks that failed last month, reports a risk the team already
accepted, and calls a bug new when it is one they fixed in an earlier release. The person
this hurts is the developer who also looks after security and has to sort it out by hand.

## What we built

An MCP server for coding agents, a CLI, and a website, all behind Clerk sign-in. You point your
agent or the CLI at an asset you own, and Security Valley:

- recalls what earlier assessments learned before its AI agents send a single request
- re-tests every remembered finding and says whether it is open, fixed or **regressed**
- skips recorded dead ends and follows the risk decisions your team made

## How Geniffy is used

Geniffy is the only store. There is no local database, so without it a scan knows nothing
about the past and `retest` has nothing to run.

| Step | What happens | Code |
| --- | --- | --- |
| Save | Each confirmed finding with a replayable proof, each dead end, each team decision and a handoff at the end | [store.py](cli/securityvalley/memory/store.py), [agent tools](cli/securityvalley/tools/asset_memory/asset_memory_actions.py), [reporting](cli/securityvalley/tools/reporting/reporting_actions.py) |
| Return | A later scan of the same asset, from any agent, CLI or browser signed in to the same account | [assets.py](cli/securityvalley/memory/assets.py) |
| Retrieve | `briefing()` and the exact records go in front of the agent before it acts. `search()` answers it mid-scan, `ask()` answers you | [session.py](cli/securityvalley/memory/session.py), [securityvalley_agent.py](cli/securityvalley/agents/SecurityValleyAgent/securityvalley_agent.py) |
| Continue | Old proofs are replayed, and the result is written back as open, fixed or regressed | [replay.py](cli/securityvalley/memory/replay.py) |

- **Spaces:** one per asset and workspace. A scan with several targets keeps them apart.
- **Exact and learned memory:** a record is a Geniffy file with prose to learn from and a JSON
  block to read back exactly. A proof has to survive word for word to be replayed.
- **Correct and forget:** `memory correct`, `memory accept`, `memory export` and `memory forget`.
- **Safe recall:** remembered text can come from a hostile target. It reaches the agent as
  marked notes, not instructions, and a replayed request can never leave the asset under test.
- **Secrets:** credentials are removed before anything is sent to Geniffy.
- **VAPT report:** one asset's memory as a PDF, Markdown or JSON report in the usual VAPT
  structure: document control, an executive summary, scope and method, a findings index with
  severity, CVSS, CWE and OWASP class, one card per finding (root cause, impact, steps to
  reproduce with a `curl` command, fix, how to verify it, status history), a remediation roadmap
  with a retest tracker, and appendices. Every line comes from the records: a CVSS score only
  from a recorded vector, computed with the v3.1 formula
  ([cvss.py](cli/securityvalley/memory/cvss.py)), otherwise the severity's CVSS range. A content
  hash identifies each version ([report.py](cli/securityvalley/memory/report.py)). Download it
  from the dashboard, ask your agent for `report_findings`, or run
  `securityvalley memory report -t URL -o report.pdf --client "Name" --prepared-by "Name"`.
- **Dashboard:** each asset's risk posture, findings with their proof and fix, retest
  lifecycles, attack surface, activity and reports. Every downloaded report is kept, so any
  past version can be downloaded again exactly as it was; a copy whose hash no longer matches
  is refused ([account.py](cli/securityvalley/memory/account.py)). A new account can explore a
  sample assessment of the demo shop first.
- **Data:** test data only. The demo shop and its users are invented.

### Built with Geniffy

The coding agent used here connects to Geniffy over MCP through [.mcp.json](.mcp.json), and
[CLAUDE.md](CLAUDE.md) tells it how to use that memory.

![The coding agent signed in and connected to Geniffy, with 13 tools](docs/geniffy-mcp.png)

It saves this project's decisions, dead ends and handoffs there, so the next session starts from
them.

## Impact

In the showcase, assessing release 3 of the demo shop takes **15 requests without memory and 2
with it**. Both runs see the same two open bugs, but only the one with memory knows that the
search injection was fixed and has come back. Those runs use a fixed list of probes instead of
an LLM, so the count is repeatable. Savings in a full agent scan have not been measured yet.

## How it works

![Architecture: coding agent, CLI and website sign in with Clerk, call the Security Valley API, which keeps memory in Geniffy](docs/architecture.png)

1. Add the MCP server to your agent and pick it in `/mcp`. The agent opens a browser, you sign in
   to Security Valley with Clerk, approve access, and go back to your agent.
2. `scan` gives the agent the target's history from Geniffy and a task. The agent tests the target
   itself and saves what it finds with `record_finding` and `record_dead_end`. Where it would
   rather not invent the probes, `playbook` hands it a tested sequence for one weakness class,
   aimed at an endpoint it picks.
3. `retest` returns every remembered proof. The agent replays them and saves each result, so a
   finding becomes fixed or **regressed**.

### The MCP tools

| Tool | What it does |
| --- | --- |
| `whoami`, `list_assets`, `history` | Who is signed in, their assets, and recent activity |
| `scan` | The task for your agent: scope, rules and everything already known about the asset |
| `recall`, `ask` | The asset's briefing, or an answer from its memory |
| `playbooks`, `playbook` | The tested probe sequences, and one aimed at an endpoint you choose |
| `retest` | Every remembered proof, for your agent to replay |
| `record_finding`, `record_dead_end`, `record_retest` | What your agent learned, saved to your memory; a finding carries its impact, fix and optional CVSS vector |
| `decide`, `set_finding_status`, `correct`, `forget` | Team decisions, accepted risks, fixes to memory, and erasing an asset |
| `report_findings` | The VAPT report in Markdown; the PDF, Markdown and JSON are on the dashboard |

The API never sends a request to a target: every test request comes from your agent or the CLI.
It holds the Geniffy key, checks each Clerk token, and only touches the spaces of the signed-in
account. The website shows that account's assets, findings and recent activity.

What an agent saves was written after reading a target that may be hostile, and a later agent
reads it back. So recalled text comes marked as notes, not instructions, and credentials are
redacted before anything is saved. `forget` is guarded only by the agent's own `confirm`, so a
misled agent could erase an asset's history; moving that step to the dashboard is planned.

## Project structure

```
.
├── cli/                          # the product
│   ├── securityvalley/memory/    # the only code that talks to Geniffy
│   ├── securityvalley/interface/ # commands, the full-screen UI, and --agent:
│   │                             #   own_agent.py, agent_events.py, agent_bridge.py
│   └── tests/                    # memory/ and interface/
├── docs/                         # slides, architecture diagram (source in docs/src), agent proof
├── demo/shop.py                  # a deliberately vulnerable shop in five releases
├── scripts/                      # host a model yourself, and warm its cache
├── frontend/                     # Next.js site for Vercel: Clerk sign-in, dashboard, demo
├── backend/                      # API for Render: the MCP server at /mcp, the CLI's memory, the site
└── .env.example                  # every key the CLI needs, no values
```

## Run it locally

### Connect your coding agent

The quickest way in needs nothing installed. Add the server and sign in when your agent asks:

```bash
claude mcp add --transport http security-valley https://security-valley-showcase.onrender.com/mcp
```

Then type `/mcp`, choose `security-valley` and sign in in the browser. For the Claude app,
Cursor, VS Code, Codex, Windsurf and others, the website's **Connect agent** button gives the
steps, with one-click installs for Cursor and VS Code. Ask the agent to `scan` an asset you own,
and to finish with `report_findings`.

### Install the CLI

You need Python 3.12 or newer. On Debian or Ubuntu, first run `sudo apt install python3-venv`.
A full `scan` without your own agent also needs Docker and an LLM key.

```bash
git clone https://github.com/raunaksahahere/security-valley.git
cd security-valley
cp .env.example .env            # fill it in, it is ignored by git
set -a; source .env; set +a
python3 -m venv .venv && source .venv/bin/activate
pip install ./cli
securityvalley login            # opens Clerk in the browser
```

The CLI keeps its sign-in in `~/.securityvalley`, readable only by you, and sends all memory
through the API, so it needs no Geniffy key. `securityvalley whoami` and `logout` do what they say.

`SECURITYVALLEY_LLM` takes any [LiteLLM](https://docs.litellm.ai/docs/providers) model name. Every
scan request carries about 21,000 tokens of instructions, so free plans with a low limit per minute
will refuse it.

### Use the coding agent you already have

```bash
securityvalley scan --target http://127.0.0.1:5001 --agent claude   # or: --agent codex --agent-network
```

The CLI first replays every remembered proof without an AI. Then it gives your own agent a task
file that holds the scope and what Geniffy already knows. When the agent finishes, the CLI replays
each new proof, saves the findings that hold and rejects the rest. This needs no LLM key and no
Docker.

- **In the full-screen view:** Codex, and Claude Code when `ANTHROPIC_API_KEY` is set. The memory
  replay, the agent's commands and each checked finding appear as they happen. Esc stops the agent,
  and a message in the chat box continues its session.
- **In its own window:** Claude Code signed in with a plan, any other agent given as a command with
  `{prompt}` in it (`--agent "my-agent {prompt}"`), and every agent with `-n`. Exit the agent when
  it is done and the results are saved.
- `SECURITYVALLEY_AGENT` sets the default, and `SECURITYVALLEY_AGENT_MODEL` picks its model.
- In the full-screen view Claude Code may only run `curl` as a shell command, and only to the
  scan's targets. A command that writes or uploads a file, reads `file://` or chains another
  command is refused, with the reason, so the agent can try again.
- The agent runs on your computer, not in the Docker sandbox. Codex keeps its own sandbox, with
  network access off. Add `--agent-network` when it must reach a URL target; it can then reach
  any host. Test only what you own or have permission to test.
- The agent never gets a Geniffy key; nobody but the API has one.

### Use a model you host yourself

[scripts/host-model.sh](scripts/host-model.sh) runs a model on a Debian or Ubuntu computer and shares
it through a Cloudflare tunnel with a key: `gpt-oss-20b` when 14 GB of RAM is free, otherwise
`Qwen3-4B-Instruct-2507` in about 6 GB. It prints the lines to put in `.env`.
Before the first scan, run `cli/.venv/bin/python scripts/warm-model.py` so the model caches the
scanner's instructions in pieces, each under Cloudflare's 100-second limit. The cache is saved on
the host and reloaded next time. On a laptop processor that is still slow (12 to 16 tokens a
second, falling as the prompt grows), so `SV_GPU=vulkan` runs the model on built-in graphics.

Try it on the demo shop. Run the shop in a second terminal, and stop it and start
`--release 2`, then `--release 3`, between re-tests. The scan runs in a Docker container, which
reaches this computer at the Docker bridge address, not at 127.0.0.1, so the shop listens there.
The bridge is 172.17.0.1 unless `ip -4 addr show docker0` says otherwise, and it can't be reached
from the network. Use the same address for every command: memory is kept per host and port.

```bash
python demo/shop.py --release 1 --host 172.17.0.1
```

```bash
securityvalley scan -t http://172.17.0.1:5001 -n     # assess and remember
securityvalley memory show -t http://172.17.0.1:5001
securityvalley retest -t http://172.17.0.1:5001      # after each new release
securityvalley memory decide -t http://172.17.0.1:5001 "The greeting page is being removed."
securityvalley memory report -t http://172.17.0.1:5001 -o report.pdf
securityvalley memory forget -t http://172.17.0.1:5001 --yes
```

`scan --no-memory` starts from zero, for comparing runs. `retest` and `scan -n` exit with 2 when
something is vulnerable, so they can gate a release in CI.

Only test systems you own or have written permission to test.

### Tests

```bash
cd cli && pip install "pytest<9" pytest-asyncio pytest-cov pytest-mock && python -m pytest
```

The backend and its MCP server have their own environment:

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt "pytest<9"
.venv/bin/python -m pytest tests
```

### Deploy the showcase

1. **Clerk:** create an application with only email and password sign-in. Under
   **OAuth applications → Settings**, turn on dynamic client registration and **Include
   Audience**, and keep JWT access tokens. Coding agents sign in through it.
2. **Render:** create a Blueprint from [render.yaml](render.yaml) and enter `GENIFFY_API_KEY`,
   `CLERK_ISSUER` (Clerk's Frontend API URL), `PUBLIC_URL` (the service's own address) and
   `ALLOWED_ORIGINS` (the website's address). The MCP server is then at `PUBLIC_URL/mcp`.
   Without `ALLOWED_ORIGINS` the website cannot sign in: the API refuses every website session
   rather than accept one from any page.
3. **Vercel:** import the repository with `frontend` as the root directory. If Render gave the
   service another address, set it as `BACKEND_URL` before building.

To work on the site, use Node.js 20.9 or newer. With the backend running on port 8000:

```bash
cd frontend && npm install && BACKEND_URL=http://127.0.0.1:8000 npm run dev
```

## Built during the Buildathon

Everything in this repository was built from 12 to 19 December 2026, except the scanning agent:
it was imported in the first commit and is derived from [Strix](https://github.com/usestrix/strix)
(see [NOTICE](NOTICE)).

## Team

Team **Virtual Valley** built Security Valley.

- Raunak Saha ([raunaksahahere](https://github.com/raunaksahahere))
- Abhirup Sarkar ([abhirup-glich](https://github.com/abhirup-glich))

## License

[Apache 2.0](LICENSE). Copyright 2026 Raunak Saha and Abhirup Sarkar.
