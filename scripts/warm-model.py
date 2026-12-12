"""Load the scanner's instructions into a self-hosted model's cache a piece at a time.

Through a Cloudflare tunnel a request must start answering within 100 seconds. On a
processor, the first scan request (about 21,000 tokens) takes longer than that, but once
the model has cached it, later requests only send what is new.

Run it from the repository root once each time the model starts, after loading .env:
    cli/.venv/bin/python scripts/warm-model.py

When the server keeps slots on disk (scripts/host-model.sh starts it that way), the warmed
cache is saved at the end and reloaded next time, which takes seconds instead of minutes.
"""

import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cli"))

from securityvalley.llm import LLM, LLMConfig
from securityvalley.llm.request_queue import complete


# The 4B model on Abhirup's laptop reads 12 to 16 tokens a second once it is hot, so each of
# 20 steps adds about 1,050 tokens (70 to 90 seconds), under the tunnel's 100. A step that
# runs over still gets cached, and the client's retry then answers from the cache.
# Set WARM_STEPS for a faster or slower machine.
STEPS = int(os.getenv("WARM_STEPS", "20"))


def slot(action: str, filename: str) -> bool:
    """Ask llama-server to save or restore its one slot. False if the server can't."""
    base = os.environ.get("LLM_API_BASE", "").removesuffix("/").removesuffix("/v1")
    request = urllib.request.Request(
        f"{base}/slots/0?action={action}",
        data=json.dumps({"filename": filename}).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {os.environ.get('LLM_API_KEY', '')}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            return response.status == 200
    except (urllib.error.URLError, TimeoutError, ValueError):
        return False


def main() -> None:
    config = LLMConfig(prompt_modules=["root_agent"])
    prompt = LLM(config, agent_name="SecurityValleyAgent").system_prompt
    # The cache only fits this exact model and prompt, so both are in the file name
    model = config.model_name.rsplit("/", 1)[-1]
    filename = f"warm-{model}-{hashlib.sha256(prompt.encode()).hexdigest()[:12]}.bin"
    if slot("restore", filename):
        print("Reloaded the saved cache. Start the scan now.")
        return
    for step in range(1, STEPS + 1):
        part = prompt[: len(prompt) * step // STEPS]
        started = time.time()
        complete(
            model=config.model_name,
            messages=[
                {"role": "system", "content": part},
                {"role": "user", "content": "Reply with OK."},
            ],
            max_tokens=1,
            timeout=config.timeout,
        )
        print(f"Step {step} of {STEPS}: {time.time() - started:.0f} seconds", flush=True)
    if slot("save", filename):
        print("Saved the cache, so the next warm-up takes seconds.")
    print("Ready. Start the scan now.")


if __name__ == "__main__":
    main()
