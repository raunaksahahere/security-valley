#!/usr/bin/env bash
# Host a model for Security Valley on this computer and share it through a Cloudflare tunnel.
# For Debian or Ubuntu on x86-64. Run: bash host-model.sh   Stop: Ctrl+C
# It picks the model from the free RAM: gpt-oss-20b (12.1 GB file) with 14 GB free,
# otherwise Qwen3-4B-Instruct-2507 (2.5 GB file, about 6 GB in use).
# Files go into ~/security-valley-model. Nothing is installed system-wide.
# SV_GPU=vulkan runs the model on the built-in graphics (for example a Radeon 680M), which
# reads prompts much faster than the processor. It needs: sudo apt install libvulkan1 mesa-vulkan-drivers
set -euo pipefail

DIR="${SV_MODEL_DIR:-$HOME/security-valley-model}"
PORT=8088

LLAMA_TAG=b13171
LLAMA_SHA=9dfd06783e12d2d03db426fa77497f380acea847b8b3ce1c24b9d6b11b401e9b
LLAMA_VULKAN_SHA=40233e459624654c2d05cc4e43df51c3072be4ac255e3d83e69380fe1a2708b0
CLOUDFLARED_VERSION=2026.12.0
CLOUDFLARED_SHA=55a73f40dfac9bee4a3bde83d8e8ff9364ba35816c4921adca949dc4fb9ba3ef

for tool in curl sha256sum tar openssl; do
  command -v "$tool" >/dev/null || { echo "Please install $tool first: sudo apt install $tool"; exit 1; }
done
[ "$(uname -m)" = x86_64 ] || { echo "This script is for x86-64 computers."; exit 1; }
if [ "${SV_GPU:-}" = vulkan ]; then
  # ldconfig is not on a normal user's PATH on Debian, and grep -q would fail it under pipefail
  [[ $(PATH=$PATH:/usr/sbin:/sbin ldconfig -p) == *libvulkan.so.1* ]] || { echo "Please install Vulkan first: sudo apt install libvulkan1 mesa-vulkan-drivers"; exit 1; }
  BUILD=vulkan-x64 BUILD_SHA=$LLAMA_VULKAN_SHA GPU_ARGS=(-ngl 99)
else
  BUILD=x64 BUILD_SHA=$LLAMA_SHA GPU_ARGS=()
fi

free_gb=$(awk '/MemAvailable/ { printf "%d", $2 / 1048576 }' /proc/meminfo)
if [ "${SV_MODEL:-}" = gpt-oss-20b ] || { [ -z "${SV_MODEL:-}" ] && [ "$free_gb" -ge 14 ]; }; then
  MODEL=gpt-oss-20b CONTEXT=65536 HISTORY=48000
  MODEL_URL=https://huggingface.co/ggml-org/gpt-oss-20b-GGUF/resolve/main/gpt-oss-20b-MXFP4.gguf
  MODEL_SHA=27cd6c432c7672cb812a92f611cf3ba7bbc35928262bb1e1253ff4ee6ae35901
else
  MODEL=qwen3-4b-instruct-2507 CONTEXT=40960 HISTORY=34000
  MODEL_URL=https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf
  MODEL_SHA=3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597
  if [ "$free_gb" -lt 7 ]; then
    echo "Warning: only $free_gb GB of RAM is free and the model needs about 6 GB. Close other programs."
  fi
fi
echo "Using $MODEL with a $CONTEXT-token context ($free_gb GB of RAM free)."

mkdir -p "$DIR" && cd "$DIR"

fetch() {  # url file sha256
  if [ -f "$2" ] && echo "$3  $2" | sha256sum -c --status; then return; fi
  echo "Downloading $2"
  curl -fL --retry 3 -C - -o "$2.part" "$1"
  echo "Checking $2"
  echo "$3  $2.part" | sha256sum -c --status || { rm -f "$2.part"; echo "$2 is damaged. Run again."; exit 1; }
  mv "$2.part" "$2"
}

fetch "https://github.com/ggml-org/llama.cpp/releases/download/$LLAMA_TAG/llama-$LLAMA_TAG-bin-ubuntu-$BUILD.tar.gz" "llama-$BUILD.tar.gz" "$BUILD_SHA"
fetch "https://github.com/cloudflare/cloudflared/releases/download/$CLOUDFLARED_VERSION/cloudflared-linux-amd64" cloudflared "$CLOUDFLARED_SHA"
fetch "$MODEL_URL" "$MODEL.gguf" "$MODEL_SHA"
# Each build gets its own folder, so switching between them never mixes their files
mkdir -p "build-$BUILD"
[ -n "$(find "build-$BUILD" -name llama-server -type f)" ] || tar xzf "llama-$BUILD.tar.gz" -C "build-$BUILD"
SERVER=$(find "build-$BUILD" -name llama-server -type f | head -1)
chmod +x cloudflared

# The key stays the same between runs. Share it privately, never in a public chat or repo.
[ -s api-key ] || (umask 077 && openssl rand -hex 32 > api-key)

cleanup() { kill "${server_pid:-}" "${tunnel_pid:-}" 2>/dev/null || true; }
trap cleanup EXIT INT TERM

echo "Starting the model. Loading takes a minute or two."
# An 8-bit cache halves the memory the context takes. slots/ keeps the warmed cache on disk,
# so scripts/warm-model.py can reload it in seconds after a restart instead of rebuilding it.
# Reading a prompt uses every processor thread (-tb); answering uses the default.
mkdir -p slots
"./$SERVER" -m "$MODEL.gguf" --host 127.0.0.1 --port "$PORT" \
  -c "$CONTEXT" -np 1 --jinja -fa on -ctk q8_0 -ctv q8_0 -tb "$(nproc)" "${GPU_ARGS[@]}" \
  --slot-save-path "$DIR/slots" --api-key-file api-key > server.log 2>&1 &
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

SECURITYVALLEY_LLM=openai/$MODEL
LLM_API_BASE=$url/v1
LLM_API_KEY=$(cat api-key)
LLM_MAX_CONTEXT_TOKENS=$HISTORY

Keep this window open while they scan. Press Ctrl+C to stop sharing.
EOF
wait "$server_pid"
