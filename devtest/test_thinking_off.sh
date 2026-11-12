#!/usr/bin/env bash
# Test C: the rebuilt Q4 summary request, streamed through a throwaway proxy (port 4003) with reasoning off for summaries.
here=$(cd "$(dirname "$0")" && pwd); cd "$here" || exit 1
cp "${HOOK_SRC:-$HOME/lscb/qwen_hook.py}" qwen_hook.py && cp ~/lscb/litellm.yaml litellm-C.yaml && rm -f hook-C.jsonl
set -a; . ~/lscb/purdue.env; . ~/lscb/.env; set +a
PROXY_HOOK_LOG="$here/hook-C.jsonl" PROXY_SUMMARY_THINKING=off \
  ~/lscb/proxy-venv/bin/litellm --config litellm-C.yaml --host 127.0.0.1 --port 4003 > proxy-C.log 2>&1 & px=$!
for i in $(seq 60); do curl -sf -m 2 http://127.0.0.1:4003/health/liveliness >/dev/null && break; sleep 1; done
PORT=4003 HOOK_LOG="$here/hook-C.jsonl" bash replay_stream.sh "$here/replay_B.json"
kill $px 2>/dev/null
