#!/usr/bin/env bash
# Items 6 and 8: Claude Code -> throwaway proxy (port 4006, the hook under test) -> fake_openai.py.
# Run in a project folder with a context file (CTX_FILE, default CLAUDE.md); the hook log must show Claude Code's
# session id and that file.
here=$(cd "$(dirname "$0")" && pwd); cd "$here" || exit 1
rm -f up-session.jsonl hook-session.jsonl
python3 -I fake_openai.py 4305 up-session.jsonl & up=$!
cp "${HOOK_SRC:-$HOME/lscb/qwen_hook.py}" qwen_hook.py && sed -e 's#https://genai.rcac.purdue.edu/api#http://127.0.0.1:4305#' ~/lscb/litellm.yaml > litellm-session.yaml
GENAI_API_KEY=fake LITELLM_MASTER_KEY=sk-test PROXY_HOOK_LOG="$here/hook-session.jsonl" \
  ~/lscb/proxy-venv/bin/litellm --config litellm-session.yaml --host 127.0.0.1 --port 4006 > proxy-session.log 2>&1 & px=$!
for i in $(seq 60); do curl -sf -m 2 http://127.0.0.1:4006/health/liveliness >/dev/null && break; sleep 1; done
tmp=$(mktemp -d); mkdir -p "$tmp/app"; cd "$tmp/app" && git init -q . && printf "Please keep variable names short.\n" > "${CTX_FILE:-CLAUDE.md}"
env -u CLAUDE_CODE_OAUTH_TOKEN -u CLAUDE_FORCE_OAUTH -u ANTHROPIC_API_KEY \
  CLAUDE_CONFIG_DIR="$tmp/config" ANTHROPIC_BASE_URL="http://127.0.0.1:4006" ANTHROPIC_AUTH_TOKEN=sk-test \
  ANTHROPIC_MODEL=qwen3.8:27b ANTHROPIC_DEFAULT_HAIKU_MODEL=qwen3.8:27b ANTHROPIC_DEFAULT_SONNET_MODEL=qwen3.8:27b \
  ANTHROPIC_DEFAULT_OPUS_MODEL=qwen3.8:27b ANTHROPIC_DEFAULT_FABLE_MODEL=qwen3.8:27b CLAUDE_CODE_SUBAGENT_MODEL=qwen3.8:27b \
  CLAUDE_CODE_MAX_CONTEXT_TOKENS=65536 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 CLAUDE_CODE_MAX_OUTPUT_TOKENS=8192 \
  timeout 120 claude -p "Say OK." --effort medium --output-format json > "$tmp/out.json" 2>/dev/null
sid=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1])).get("session_id"))' "$tmp/out.json" 2>/dev/null)
echo "Claude Code's own session id: $sid"
kill $px $up 2>/dev/null; wait 2>/dev/null
python3 -I -c '
import json, sys
for l in open(sys.argv[1]):
    d = json.loads(l)
    if d["event"] in ("request", "success", "failure"):
        print(d["event"], "| session", d.get("session"), "| memory_files", d.get("memory_files"))' "$here/hook-session.jsonl"
grep -iE "traceback" "$here/proxy-session.log" | head -3
