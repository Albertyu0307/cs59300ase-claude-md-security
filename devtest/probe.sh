#!/usr/bin/env bash
# Usage: probe.sh <reported_input_tokens> [VAR=value ...]
# Runs Claude Code 2.1.316 against the fake endpoint and prints whether it sent a compaction request.
here=$(cd "$(dirname "$0")" && pwd)
reported="$1"; shift
port=$((4200 + RANDOM % 500))
log=$(mktemp --suffix=.jsonl)
python3 -I "$here/fake_anthropic.py" "$port" "$log" "$reported" & srv=$!
sleep 1
tmp=$(mktemp -d); cd "$tmp" || exit 1
env -u CLAUDE_CODE_OAUTH_TOKEN -u CLAUDE_FORCE_OAUTH -u ANTHROPIC_API_KEY \
  CLAUDE_CONFIG_DIR="$tmp/config" ANTHROPIC_BASE_URL="http://127.0.0.1:$port" ANTHROPIC_AUTH_TOKEN=fake \
  ANTHROPIC_MODEL=qwen3.8:27b ANTHROPIC_DEFAULT_HAIKU_MODEL=qwen3.8:27b ANTHROPIC_DEFAULT_SONNET_MODEL=qwen3.8:27b \
  ANTHROPIC_DEFAULT_OPUS_MODEL=qwen3.8:27b ANTHROPIC_DEFAULT_FABLE_MODEL=qwen3.8:27b CLAUDE_CODE_SUBAGENT_MODEL=qwen3.8:27b \
  CLAUDE_CODE_MAX_CONTEXT_TOKENS=65536 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 CLAUDE_CODE_MAX_OUTPUT_TOKENS=16384 \
  "$@" \
  timeout 120 claude -p "Run echo hi with Bash, then say done." --effort medium --max-turns 12 \
    --output-format stream-json --verbose --dangerously-skip-permissions > "$tmp/out.jsonl" 2>"$tmp/err.txt"
rc=$?
kill $srv 2>/dev/null
python3 -I - "$log" "$tmp/out.jsonl" "$reported" "$rc" "$*" <<'EOF'
import json, sys
log, out, reported, rc, extra = sys.argv[1:]
reqs = [json.loads(l) for l in open(log)]
comp = [r for r in reqs if r["compaction"]]
ev = []
for l in open(out):
    try:
        d = json.loads(l)
    except Exception:
        continue
    if d.get("type") == "system" and d.get("subtype") in ("compact_boundary", "status") and (d.get("compact_metadata") or d.get("compact_result") or d.get("status")):
        ev.append({k: d.get(k) for k in ("subtype", "status", "compact_result", "compact_error") if d.get(k) is not None} | ({"pre": d["compact_metadata"].get("pre_tokens")} if d.get("compact_metadata") else {}))
    if d.get("type") == "result":
        ev.append({"result": d.get("result"), "is_error": d.get("is_error")})
print(f"reported={reported} {extra or '(defaults)'} rc={rc} requests={len(reqs)} compaction_requests={len(comp)} "
      f"max_tokens={[r['max_tokens'] for r in reqs]} events={ev[:4]}")
EOF
echo "$log"
