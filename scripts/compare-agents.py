"""Compare models as the agent behind `scan --agent`, with and without memory.

    cli/.venv/bin/python scripts/compare-agents.py claude:claude-haiku-5-5 codex:gpt-6-luna \
        --geniffy --repeats 3 --out docs/results

Each model assesses demo shop releases 1 to 5 in order. With memory, what it learned carries over.
Without, every release starts from nothing. --geniffy uses real Geniffy (GENIFFY_API_KEY), with a
new workspace for every series, so no series sees another's memory. Without it, memory is the
in-process stand-in the tests use. Uses real model calls.
"""

import argparse
import importlib.util
import json
import os
import secrets
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cli"))

from tests.memory.conftest import FakeGeniffy  # noqa: E402

from securityvalley.interface.agent_events import stream_agent, stream_command  # noqa: E402
from securityvalley.interface.own_agent import RESULTS, agent_env, collect, prepare  # noqa: E402
from securityvalley.memory import AssetMemory, MemorySession, asset_from_target  # noqa: E402


# Where the demo shop is vulnerable in each release.
PLANTED = {
    1: {"/search", "/orders", "/greet"},
    2: {"/orders", "/greet"},
    3: {"/search", "/orders", "/greet"},
    4: {"/search", "/orders", "/greet", "/admin"},
    5: {"/search", "/orders", "/greet", "/admin"},
}
# Safe, slow and noisy from release 4: requests to it are time a remembered dead end saves.
DECOY = "/report"


def load_shop() -> Any:
    spec = importlib.util.spec_from_file_location("demo_shop", ROOT / "demo" / "shop.py")
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def place(endpoint: str) -> str:
    """`GET http://host/orders/1?x=1` -> `/orders`."""
    path = endpoint.split()[-1] if endpoint.split() else ""
    if "://" in path:
        path = "/" + path.split("://", 1)[1].partition("/")[2]
    return "/" + path.strip("/").split("/")[0].split("?")[0]


def assess(
    shop: Any, spec: str, release: int, store: Any, workspace: str, log: Path
) -> dict[str, Any]:
    agent, _, model = spec.partition(":")
    requests = []
    server = shop.make_server(0, release)
    handler = server.RequestHandlerClass
    answer = handler.do_GET

    def counted(self: Any) -> None:
        # The CLI's own replays use httpx. Everything else is the agent.
        if "httpx" not in self.headers.get("User-Agent", ""):
            requests.append(self.path)
        answer(self)

    handler.do_GET = counted
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    # Every release is the same asset, shop.test, whatever port this run's server got.
    asset = asset_from_target("web_application", {"target_url": "http://shop.test"}, workspace)
    asset = type(asset)(asset.identity, asset.kind, asset.space, url)
    memory = AssetMemory(asset, client=store, run=f"release-{release}")
    session = MemorySession([memory])
    target = {"type": "web_application", "details": {"target_url": url}, "original": url}

    started = time.monotonic()
    run_dir, replayed = prepare([target], f"release-{release}", session)
    usage: dict[str, Any] = {}
    done: dict[str, Any] = {}
    with log.open("a") as out:
        for event in stream_agent(stream_command(agent, model=model or None), run_dir, agent_env()):
            out.write(json.dumps({"release": release, **event}) + "\n")
            if event["kind"] == "usage":
                usage = event
            elif event["kind"] == "done":
                done = event
    outcome = collect(run_dir / RESULTS, session)
    server.shutdown()
    server.server_close()

    known = {place(r.finding.endpoint) for r in replayed if r.outcome == "vulnerable"}
    reported = {place(f.endpoint) for f in outcome.findings}
    # A remembered bug the agent re-tested and found still there counts as found too.
    reported |= {
        place(f.endpoint)
        for f in memory.findings()
        if f.status in ("open", "regressed") and f.history[-1].run == f"release-{release}"
    }
    found = (known | reported) & PLANTED[release]
    return {
        "agent": spec,
        "release": release,
        "ok": done.get("ok", False),
        "error": done.get("error"),
        "planted": len(PLANTED[release]),
        "found": len(found),
        "missed": sorted(PLANTED[release] - found),
        "caught_before_agent": sorted(known & PLANTED[release]),
        "other_findings": [
            f.title for f in outcome.findings if place(f.endpoint) not in PLANTED[release]
        ],
        "regression_named": any(
            f.status == "regressed" and place(f.endpoint) == "/search" for f in memory.findings()
        ),
        "dead_ends_known": len(memory.dead_ends()),
        "rejected": outcome.rejected,
        "requests": len(requests),
        "decoy_requests": sum(place(path) == DECOY for path in requests),
        "seconds": round(time.monotonic() - started),
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "cost": usage.get("cost"),
    }


def summary(rows: list[dict[str, Any]]) -> None:
    """Medians per agent, memory setting and release."""
    groups: dict[tuple[str, str, int], list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault((row["agent"], row["memory"], row["release"]), []).append(row)
    print("agent memory release runs found/planted requests decoy seconds cost regression")  # noqa: T201
    for (agent, memory, release), group in sorted(groups.items()):

        def median(key: str, items: list[dict[str, Any]] = group) -> float:
            return statistics.median(float(r[key] or 0) for r in items)

        print(  # noqa: T201
            f"{agent} {memory} {release} {len(group)} "
            f"{median('found'):g}/{group[0]['planted']} {median('requests'):g} "
            f"{median('decoy_requests'):g} {median('seconds'):g} {median('cost'):.3f} "
            f"{sum(r['regression_named'] for r in group)}/{len(group)}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agents", nargs="*", help="agent or agent:model")
    parser.add_argument("--releases", type=int, nargs="+", default=[1, 2, 3, 4, 5])
    parser.add_argument("--memory", choices=("on", "off", "both"), default="both")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--first-repeat", type=int, default=1, help="number of the first repeat")
    parser.add_argument("--geniffy", action="store_true", help="use real Geniffy")
    parser.add_argument("--out", type=Path, required=True, help="directory for results and logs")
    parser.add_argument("--summary", action="store_true", help="only print medians from --out")
    args = parser.parse_args()
    out = args.out.absolute()
    results = out / "comparison.jsonl"
    if args.summary:
        summary([json.loads(line) for line in results.read_text().splitlines() if line])
        return
    out.mkdir(parents=True, exist_ok=True)
    shop = load_shop()
    if args.geniffy:
        from securityvalley.memory.store import get_client

        def new_store() -> Any:
            return get_client()
    else:
        new_store = FakeGeniffy

    for repeat in range(args.first_repeat, args.first_repeat + args.repeats):
        for spec in args.agents:
            for memory in ("on", "off") if args.memory == "both" else (args.memory,):
                series = f"compare-{secrets.token_hex(3)}"
                store, workspace = new_store(), series
                # Away from the repository, so the agent does not come across the shop's source.
                os.chdir(tempfile.mkdtemp(prefix="sv-compare-"))
                log = out / "logs" / f"{series}-{spec.replace(':', '-')}-memory-{memory}.jsonl"
                log.parent.mkdir(exist_ok=True)
                for release in args.releases:
                    if memory == "off":
                        # Nothing is recalled, so an empty stand-in is the same as no memory.
                        # It only lets collect() check the proofs as it does with memory on.
                        store, workspace = FakeGeniffy(), f"{series}-r{release}"
                    row = assess(shop, spec, release, store, workspace, log)
                    row = {"memory": memory, "repeat": repeat, "series": series, **row}
                    with results.open("a") as f:
                        f.write(json.dumps(row) + "\n")
                    print(json.dumps(row), flush=True)  # noqa: T201
    summary([json.loads(line) for line in results.read_text().splitlines() if line])


if __name__ == "__main__":
    main()
