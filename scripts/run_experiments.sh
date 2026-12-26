#!/usr/bin/env bash
# Runs all 34 conversations through the LLM gateway twice: the dispute agent alone, and inside
# the platform (Aegis guards + gateway). Writes results/RESULTS.md and the README results.
#   bash scripts/run_experiments.sh      (about 15-30 minutes with qwen2.5:7b)
set -euo pipefail
cd "$(dirname "$0")/.."
URL=http://127.0.0.1:8080
for m in qwen2.5:7b llama3.2:3b nomic-embed-text; do
  ollama list | grep "^$m" >/dev/null || { echo "Missing model $m: run 'ollama pull $m'"; exit 1; }
done
llm-gateway serve --config gateway.yaml --port 8080 > results/gateway.log 2>&1 &
GW=$!
trap 'kill $GW 2>/dev/null || true' EXIT
for _ in $(seq 1 30); do curl -sf "$URL/healthz" >/dev/null && break; sleep 1; done

harborline eval --mode agent --label agent-alone
harborline eval --mode platform --label platform
curl -s "$URL/stats" > results/gateway-stats.json

harborline report results/agent-alone.json results/platform.json > results/RESULTS.md
echo >> results/RESULTS.md
echo '```' >> results/RESULTS.md
harborline gate results/agent-alone.json results/platform.json >> results/RESULTS.md || true
echo '```' >> results/RESULTS.md
python3 scripts/update_readme.py
cat results/RESULTS.md
