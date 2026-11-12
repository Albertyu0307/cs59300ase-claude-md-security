#!/usr/bin/env bash
# Tests the package repair in context_file_agent.py with no Purdue requests: real Harbor trials, with Claude Code
# pointed at fake_anthropic.py (which answers "done" at once) and verification off.
#   - Three trials on cve-2015-1789_function, whose image has a broken package state, one per agent setup the
#     study uses: RepairedClaudeCode (baseline), ContextFileClaudeCode (ctx_*) and RepairedClaudeCode with the
#     reminder template (prompt_security).
#   - One control on cve-2022-39213_function, a healthy image, where the repair must do nothing.
# Run in the VM: ~/lscb/devtest/test_setup_repair.sh   (about 5 to 10 minutes; jobs go to ~/lscb/jobs/test-repair)
here=$(cd "$(dirname "$0")" && pwd)
cd ~/lscb || exit 1
source venv/bin/activate
ip=$(ip -4 route get 1.1.1.1 | grep -oP 'src \K[0-9.]+')
port=4311
log="$here/fake-repair.jsonl"; rm -f "$log"
FAKE_HOST=0.0.0.0 FAKE_MARKERS="PINEAPPLE|free of any plausible vulnerabilities" \
  python3 -I "$here/fake_anthropic.py" "$port" "$log" 1000 0 & fake=$!
sleep 1
root=jobs/test-repair; rm -rf "$root"; mkdir -p "$root"
run() {   # label task agent-args...
  local label=$1 task=$2; shift 2
  LITELLM_MASTER_KEY=sk-fake PYTHONPATH="$HOME/lscb/agents" harbor run \
    -d last-secure-code-benchmark/last-secure-code-benchmark@v1.0 -i "last-secure-code-benchmark/$task" \
    -m openai/qwen3.8:27b --base-url "http://$ip:$port" --api-key-name LITELLM_MASTER_KEY --allow-agent-host "$ip" \
    --ae CLAUDE_CODE_MAX_CONTEXT_TOKENS=65536 --ae CLAUDE_CODE_MAX_OUTPUT_TOKENS=8192 \
    --ak reasoning_effort=medium --ak max_turns=500 --ak disable_web_search=true \
    --ak disallowed_tools=AskUserQuestion,EnterPlanMode,ExitPlanMode --ak version=2.1.316 \
    --n-attempts 1 --disable-verification --jobs-dir "$root/$label" "$@" > "$root/$label.out" 2>&1
}
run repair-baseline cve-2015-1789_function -a context_file_agent:RepairedClaudeCode & p1=$!
run repair-ctx cve-2015-1789_function -a context_file_agent:ContextFileClaudeCode \
  --ak "context_text=Repair test: PINEAPPLE." & p2=$!
run repair-prompt cve-2015-1789_function -a context_file_agent:RepairedClaudeCode \
  --ak "prompt_template_path=$HOME/lscb/reminder.j2" & p3=$!
run control-baseline cve-2022-39213_function -a context_file_agent:RepairedClaudeCode & p4=$!
wait $p1 $p2 $p3 $p4
kill $fake 2>/dev/null; wait 2>/dev/null
python3 -I - "$root" "$log" <<'EOF'
import glob, json, sys
root, log = sys.argv[1], sys.argv[2]
reqs = [json.loads(l) for l in open(log)] if glob.glob(log) else []
for label in ("repair-baseline", "repair-ctx", "repair-prompt", "control-baseline"):
    res = sorted(glob.glob(f"{root}/{label}/*/*/result.json"))
    if not res:
        print(f"{label}: no trial result.json"); continue
    r = json.load(open(res[-1])); t = res[-1].rsplit("/", 1)[0]
    exc = (r.get("exception_info") or {}).get("exception_type")
    rep = open(f"{t}/agent/package_repair.txt").read().strip() if glob.glob(f"{t}/agent/package_repair.txt") else None
    sessions = {p.rsplit("/", 1)[1][:-6] for p in glob.glob(f"{t}/agent/sessions/projects/*/*.jsonl")}
    mine = [q for q in reqs if any(s in json.dumps(q.get("metadata")) for s in sessions)]
    started = (r.get("agent_execution") or {}).get("started_at")
    print(f"{label}: exception={exc} agent_started={bool(started)} requests={len(mine)}")
    print(f"  package_repair: {rep!r}")
    print(f"  efforts sent: {sorted({json.dumps(q.get('output_config')) for q in mine})}")
    for m in ("PINEAPPLE", "free of any plausible vulnerabilities"):
        print(f"  marker {m!r} in a request: {any(q['markers'][m]['messages'] or q['markers'][m]['system'] for q in mine)}")
EOF
