#!/usr/bin/env bash
# Host gpt-oss-20b for Security Valley on this computer and share it through a Cloudflare tunnel.
# For Debian or Ubuntu on x86-64 with 16 GB of RAM. Run: bash host-model.sh   Stop: Ctrl+C
# Downloads about 12.2 GB into ~/security-valley-model the first time. Nothing is installed system-wide.
set -euo pipefail

DIR="${SV_MODEL_DIR:-$HOME/security-valley-model}"
PORT=8088
CONTEXT=65536

LLAMA_TAG=b13171
LLAMA_SHA=9dfd06783e12d2d03db426fa77497f380acea847b8b3ce1c24b9d6b11b401e9b
CLOUDFLARED_VERSION=2026.12.0
CLOUDFLARED_SHA=55a73f40dfac9bee4a3bde83d8e8ff9364ba35816c4921adca949dc4fb9ba3ef
MODEL_URL=https://huggingface.co/ggml-org/gpt-oss-20b-GGUF/resolve/main/gpt-oss-20b-MXFP4.gguf
MODEL_SHA=27cd6c432c7672cb812a92f611cf3ba7bbc35928262bb1e1253ff4ee6ae35901

for tool in curl sha256sum tar openssl; do
  command -v "$tool" >/dev/null || { echo "Please install $tool first: sudo apt install $tool"; exit 1; }
done
[ "$(uname -m)" = x86_64 ] || { echo "This script is for x86-64 computers."; exit 1; }

free_gb=$(awk '/MemAvailable/ { printf "%d", $2 / 1048576 }' /proc/meminfo)
if [ "$free_gb" -lt 14 ]; then
  echo "Warning: only $free_gb GB of RAM is free and the model needs about 14 GB."
  echo "Close the browser and other programs, or it will be very slow."
fi

mkdir -p "$DIR" && cd "$DIR"

fetch() {  # url file sha256
  if [ -f "$2" ] && echo "$3  $2" | sha256sum -c --status; then return; fi
  echo "Downloading $2"
  curl -fL --retry 3 -C - -o "$2.part" "$1"
  echo "Checking $2"
  echo "$3  $2.part" | sha256sum -c --status || { rm -f "$2.part"; echo "$2 is damaged. Run again."; exit 1; }
  mv "$2.part" "$2"
}

fetch "https://github.com/ggml-org/llama.cpp/releases/download/$LLAMA_TAG/llama-$LLAMA_TAG-bin-ubuntu-x64.tar.gz" llama.tar.gz "$LLAMA_SHA"
fetch "https://github.com/cloudflare/cloudflared/releases/download/$CLOUDFLARED_VERSION/cloudflared-linux-amd64" cloudflared "$CLOUDFLARED_SHA"
fetch "$MODEL_URL" gpt-oss-20b.gguf "$MODEL_SHA"
[ -x "llama-$LLAMA_TAG/llama-server" ] || tar xzf llama.tar.gz
chmod +x cloudflared

# The key stays the same between runs. Share it privately, never in a public chat or repo.
[ -s api-key ] || (umask 077 && openssl rand -hex 32 > api-key)

cleanup() { kill "${server_pid:-}" "${tunnel_pid:-}" 2>/dev/null || true; }
trap cleanup EXIT INT TERM

echo "Starting the model. Loading takes a minute or two."
"./llama-$LLAMA_TAG/llama-server" -m gpt-oss-20b.gguf --host 127.0.0.1 --port "$PORT" \
  -c "$CONTEXT" -np 1 --jinja --api-key-file api-key > server.log 2>&1 &
server_pid=$!
until curl -sf "http://127.0.0.1:$PORT/health" >/dev/null; do
  kill -0 "$server_pid" 2>/dev/null || { echo "The model stopped. See $DIR/server.log"; exit 1; }
  sleep 3
done

./cloudflared tunnel --no-autoupdate --url "http://127.0.0.1:$PORT" > tunnel.log 2>&1 &
tunnel_pid=$!
url=""
for _ in $(seq 60); do
  url=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' tunnel.log | head -1 || true)
  [ -n "$url" ] && break
  sleep 1
done
[ -n "$url" ] || { echo "The tunnel did not start. See $DIR/tunnel.log"; exit 1; }

cat <<EOF

The model is online. Send these lines privately to the person running the CLI,
to put in their .env file. The address changes every time this script starts.

SECURITYVALLEY_LLM=openai/gpt-oss-20b
LLM_API_BASE=$url/v1
LLM_API_KEY=$(cat api-key)

Keep this window open while they scan. Press Ctrl+C to stop sharing.
EOF
wait "$server_pid"
