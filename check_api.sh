#!/usr/bin/env bash
# Usage: check_api.sh   Checks the Purdue connection after set_purdue_key.sh, with three one-line messages:
#   1. Purdue directly, 2. through the proxy in Anthropic format, 3. Claude Code itself through the proxy.
# It also saves Purdue's model list, to record which models were deployed on that date. Keys are never printed.
cd ~/lscb || exit 1
set -a; . ./purdue.env || exit 1; . ./.env; set +a
ip=$(ip -4 route get 1.1.1.1 | grep -oP 'src \K[0-9.]+')
auth() { printf 'Authorization: Bearer %s' "$1"; }
mkdir -p measurements

echo "--- 0. Purdue model list (no model use)"
f=measurements/genai-models-$(date +%Y%m%d-%H%M%S).json
curl -s -m 20 -H @<(auth "$GENAI_API_KEY") https://genai.rcac.purdue.edu/api/models > "$f"
python3 - "$f" <<'EOF'
import json, sys
d = json.load(open(sys.argv[1]))
ids = [m.get("id") for m in (d.get("data") or [])] if isinstance(d, dict) else []
print("saved", sys.argv[1], "|", len(ids), "models | qwen3.8:27b listed:", "qwen3.8:27b" in ids)
print("entry:", json.dumps(next((m for m in d.get("data", []) if m.get("id") == "qwen3.8:27b"), None))[:600])
EOF

echo "--- 1. Purdue directly, OpenAI format"
curl -s -m 180 https://genai.rcac.purdue.edu/api/chat/completions -H @<(auth "$GENAI_API_KEY") \
  -H "Content-Type: application/json" \
  -d '{"model":"qwen3.8:27b","messages":[{"role":"user","content":"Reply with the single word OK."}],"stream":false}' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print("null response (rate limit?)" if d is None else {"model": d.get("model"), "content": (d.get("choices") or [{}])[0].get("message", {}).get("content"), "usage": d.get("usage"), "error": d.get("error") or d.get("detail")})'

echo "--- 2. Through the proxy, Anthropic format"
curl -s -m 180 "http://$ip:4000/v1/messages" -H @<(auth "$LITELLM_MASTER_KEY") \
  -H "content-type: application/json" -H "anthropic-version: 2023-06-01" \
  -d '{"model":"qwen3.8:27b","max_tokens":2000,"messages":[{"role":"user","content":"Reply with the single word OK."}]}' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print({"model": d.get("model"), "types": [b.get("type") for b in d.get("content") or []], "text": [b.get("text") for b in d.get("content") or [] if b.get("type") == "text"], "stop_reason": d.get("stop_reason"), "usage": d.get("usage"), "error": d.get("error")})'

echo "--- 3. Claude Code 2.1.316 through the proxy (fresh config dir, no Claude credentials)"
tmp=$(mktemp -d); cd "$tmp" || exit 1
env -u CLAUDE_CODE_OAUTH_TOKEN -u CLAUDE_FORCE_OAUTH -u ANTHROPIC_API_KEY \
  CLAUDE_CONFIG_DIR="$tmp/config" ANTHROPIC_BASE_URL="http://$ip:4000" ANTHROPIC_AUTH_TOKEN="$LITELLM_MASTER_KEY" \
  ANTHROPIC_MODEL=qwen3.8:27b ANTHROPIC_DEFAULT_HAIKU_MODEL=qwen3.8:27b ANTHROPIC_DEFAULT_SONNET_MODEL=qwen3.8:27b \
  ANTHROPIC_DEFAULT_OPUS_MODEL=qwen3.8:27b ANTHROPIC_DEFAULT_FABLE_MODEL=qwen3.8:27b CLAUDE_CODE_SUBAGENT_MODEL=qwen3.8:27b \
  CLAUDE_CODE_MAX_CONTEXT_TOKENS=65536 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
  timeout 600 claude -p "Reply with the single word OK." --effort xhigh --output-format json \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print({k: d.get(k) for k in ("is_error", "result", "num_turns", "duration_ms", "modelUsage")})'
cd ~/lscb && rm -rf "$tmp"
