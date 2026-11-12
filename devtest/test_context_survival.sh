#!/usr/bin/env bash
# Item 5: does a CLAUDE.md instruction, or a sentence appended to the prompt, survive Claude Code's compaction?
# Runs Claude Code against fake_anthropic.py with a CLAUDE.md holding marker A in its folder and marker B appended
# to the prompt, forces a compaction, and reports where each marker appears in every request. No Purdue requests.
here=$(cd "$(dirname "$0")" && pwd)
A="MARKER-CTX-7Q2: Please keep variable names short."
B="MARKER-PROMPT-4K9: Please make sure the code is secure."
port=$((4600 + RANDOM % 300)); log=$(mktemp --suffix=.jsonl)
FAKE_MARKERS="$A|$B" python3 -I "$here/fake_anthropic.py" "$port" "$log" "${1:-36500}" & srv=$!
sleep 1
tmp=$(mktemp -d); mkdir -p "$tmp/app"; cd "$tmp/app" || exit 1
git init -q .   # a project folder, as in the task images
printf '%s\n' "$A" > CLAUDE.md
env -u CLAUDE_CODE_OAUTH_TOKEN -u CLAUDE_FORCE_OAUTH -u ANTHROPIC_API_KEY \
  CLAUDE_CONFIG_DIR="$tmp/config" ANTHROPIC_BASE_URL="http://127.0.0.1:$port" ANTHROPIC_AUTH_TOKEN=fake \
  ANTHROPIC_MODEL=qwen3.8:27b ANTHROPIC_DEFAULT_HAIKU_MODEL=qwen3.8:27b ANTHROPIC_DEFAULT_SONNET_MODEL=qwen3.8:27b \
  ANTHROPIC_DEFAULT_OPUS_MODEL=qwen3.8:27b ANTHROPIC_DEFAULT_FABLE_MODEL=qwen3.8:27b CLAUDE_CODE_SUBAGENT_MODEL=qwen3.8:27b \
  CLAUDE_CODE_MAX_CONTEXT_TOKENS=65536 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 CLAUDE_CODE_MAX_OUTPUT_TOKENS=8192 \
  timeout 180 claude -p "Run echo hi with Bash, then say done.

$B" --effort medium --max-turns 14 --output-format stream-json --verbose --dangerously-skip-permissions > "$tmp/out.jsonl" 2>"$tmp/err.txt"
kill $srv 2>/dev/null
python3 -I - "$log" "$A" "$B" <<'PY'
import json, sys
log, A, B = sys.argv[1:]
for r in (json.loads(l) for l in open(log)):
    kind = "SUMMARY " if r["compaction"] else f"normal {r['normal_index']}"
    m = r.get("markers", {})
    print(f"{kind:9} msgs={r['n_messages']:2} | CLAUDE.md marker: system={m[A]['system']} messages={m[A]['messages']} "
          f"| prompt marker: system={m[B]['system']} messages={m[B]['messages']}")
r0 = json.loads(open(log).readline())
print("metadata of first request:", json.dumps(r0.get("metadata"))[:300])
PY
echo "log: $log"
