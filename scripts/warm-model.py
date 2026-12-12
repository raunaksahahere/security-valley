"""Load the scanner's instructions into a self-hosted model's cache a piece at a time.

Through a Cloudflare tunnel a request must start answering within 100 seconds. On a
processor, the first scan request (about 21,000 tokens) takes longer than that, but once
the model has cached it, later requests only send what is new.

Run it from the repository root once each time the model starts, after loading .env:
    cli/.venv/bin/python scripts/warm-model.py
"""

import os
import sys
import time
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cli"))

from securityvalley.llm import LLM, LLMConfig
from securityvalley.llm.request_queue import complete


# The 4B model on Abhirup's computer reads about 45 tokens a second, so each step adds about
# 1,500 tokens (about 33 seconds). Set WARM_STEPS for a faster or slower machine.
STEPS = int(os.getenv("WARM_STEPS", "14"))


def main() -> None:
    config = LLMConfig(prompt_modules=["root_agent"])
    prompt = LLM(config, agent_name="SecurityValleyAgent").system_prompt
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
        print(f"Step {step} of {STEPS}: {time.time() - started:.0f} seconds")
    print("Ready. Start the scan now.")


if __name__ == "__main__":
    main()
