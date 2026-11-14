#!/usr/bin/env bash
# Proxy retry test: upstream fails the first 2 requests with 400 "Model not found", then succeeds.
here=$(cd "$(dirname "$0")" && pwd); cd "$here" || exit 1
rm -f up-retry.jsonl hook-retry.jsonl
FAIL_FIRST=2 python3 -I fake_openai.py 4301 up-retry.jsonl & up=$!
cp "${HOOK_SRC:-$HOME/lscb/qwen_hook.py}" qwen_hook.py && sed -e 's#https://genai.rcac.purdue.edu/api#http://127.0.0.1:4301#' ~/lscb/litellm.yaml > litellm-retry.yaml
GENAI_API_KEY=fake LITELLM_MASTER_KEY=sk-test PROXY_HOOK_LOG="$here/hook-retry.jsonl" \
  ~/lscb/proxy-venv/bin/litellm --config litellm-retry.yaml --host 127.0.0.1 --port 4002 > proxy-retry.log 2>&1 & px=$!
for i in $(seq 60); do curl -sf -m 2 http://127.0.0.1:4002/health/liveliness >/dev/null && break; sleep 1; done
t0=$(date +%s)
curl -s -m 200 http://127.0.0.1:4002/v1/messages -H "Authorization: Bearer sk-test" -H "content-type: application/json" -H "anthropic-version: 2023-06-01" \
  -d '{"model":"qwen3.8:27b","max_tokens":100,"stream":true,"messages":[{"role":"user","content":"Reply OK."}]}' | grep -oE '"(text|stop_reason)": ?"[^"]*"' | head -3
echo "seconds: $(( $(date +%s) - t0 ))"; echo "--- upstream calls"; cat up-retry.jsonl | cut -c1-120; echo "--- hook"; cut -c1-200 hook-retry.jsonl
kill $px $up 2>/dev/null; wait 2>/dev/null
