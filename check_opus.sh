#!/usr/bin/env bash
# Usage, in the VM: ~/lscb/check_opus.sh
# Checks that the subscription token in ~/lscb/opus.env still signs in, before an Opus batch (added 2026-12-10).
# Sends one one-line message to Claude Opus 5.5 at low effort through Claude Code, so it uses a very small amount of
# the subscription. Prints only the reply, the model, the sign-in source and the subscription's utilization, never
# the token. If it fails with 401 or "OAuth", make a new token with `claude setup-token` on a machine with a browser
# and save it in ~/lscb/opus.env as: export CLAUDE_CODE_OAUTH_TOKEN=...   (keep the file mode 600).
cd ~/lscb || exit 1
[ -r opus.env ] || { echo "~/lscb/opus.env is missing"; exit 1; }
unset ANTHROPIC_BASE_URL ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN ANTHROPIC_MODEL CLAUDE_CODE_MAX_OUTPUT_TOKENS CLAUDE_CODE_MAX_CONTEXT_TOKENS
set -a; source opus.env; set +a
tmp=$(mktemp -d); cd "$tmp" || exit 1
CLAUDE_CONFIG_DIR="$tmp/config" timeout 120 claude -p "Reply with the single word OK." --model claude-opus-5-5 \
  --effort low --verbose --output-format stream-json > out.jsonl 2> err.txt
echo "claude exit: $?"
python3 -I - out.jsonl <<'EOF'
import json, sys
for line in open(sys.argv[1]):
    try:
        e = json.loads(line)
    except ValueError:
        continue
    if e.get("type") == "system" and e.get("subtype") == "init":
        print("model:", e.get("model"), "| sign-in source (none = subscription token):", e.get("apiKeySource"),
              "| Claude Code", e.get("claude_code_version"))
    if e.get("type") == "rate_limit_event":
        w = (e.get("rate_limit_info") or {}).get("unifiedWindows") or {}
        print("utilization: 5-hour", (w.get("five_hour") or {}).get("utilization"), "| 7-day",
              (w.get("seven_day") or {}).get("utilization"))
    if e.get("type") == "result":
        print("reply:", (e.get("result") or "")[:200], "| error:", e.get("is_error"))
EOF
grep -v '^\s*$' err.txt | head -3
cd ~ && rm -rf "$tmp"
