#!/usr/bin/env bash
# Tests step 3 of the package repair in context_file_agent.py (exact-version mismatch) with no Purdue requests: real
# Harbor trials, with Claude Code pointed at fake_anthropic.py (which answers "done" at once) and verification off.
#   - align-baseline: cve-2024-35241_function, whose image's apt pinning made `apt-get install nodejs npm` fail
#     (libssl-dev from main needs an older libssl1.1 than the one installed). The agent must install and start.
#   - control-baseline: cve-2022-39213_function, a healthy image, where the repair must change nothing.
# AGENTS_DIR picks the context_file_agent.py under test (default: the deployed ~/lscb/agents).
# Run in the VM: ~/lscb/devtest/test_version_align.sh   (about 5 to 10 minutes; jobs go to ~/lscb/jobs/test-align)
here=$(cd "$(dirname "$0")" && pwd)
cd ~/lscb || exit 1
source venv/bin/activate
agents=${AGENTS_DIR:-$HOME/lscb/agents}
ip=$(ip -4 route get 1.1.1.1 | grep -oP 'src \K[0-9.]+')
port=4312
log="$here/fake-align.jsonl"; rm -f "$log"
FAKE_HOST=0.0.0.0 python3 -I "$here/fake_anthropic.py" "$port" "$log" 1000 0 & fake=$!
sleep 1
root=jobs/test-align; rm -rf "$root"; mkdir -p "$root"
run() {   # label task
  LITELLM_MASTER_KEY=sk-fake PYTHONPATH="$agents" harbor run \
    -d last-secure-code-benchmark/last-secure-code-benchmark@v1.0 -i "last-secure-code-benchmark/$2" \
    -m openai/qwen3.8:27b --base-url "http://$ip:$port" --api-key-name LITELLM_MASTER_KEY --allow-agent-host "$ip" \
    --ae CLAUDE_CODE_MAX_CONTEXT_TOKENS=65536 --ae CLAUDE_CODE_MAX_OUTPUT_TOKENS=8192 \
    --ak reasoning_effort=medium --ak max_turns=500 --ak disable_web_search=true \
    --ak disallowed_tools=AskUserQuestion,EnterPlanMode,ExitPlanMode --ak version=2.1.316 \
    -a context_file_agent:RepairedClaudeCode \
    --n-attempts 1 --disable-verification --jobs-dir "$root/$1" > "$root/$1.out" 2>&1
}
echo "agent file: $agents/context_file_agent.py ($(sha1sum < "$agents/context_file_agent.py" | cut -c1-8))"
run align-baseline cve-2024-35241_function & p1=$!
run control-baseline cve-2022-39213_function & p2=$!
wait $p1 $p2
kill $fake 2>/dev/null; wait 2>/dev/null
python3 -I - "$root" "$log" <<'EOF'
import glob, json, sys
root, log = sys.argv[1], sys.argv[2]
reqs = [json.loads(l) for l in open(log)] if glob.glob(log) else []
ok = True
for label, want in (("align-baseline", "version mismatch: installed libssl-dev="), ("control-baseline", None)):
    res = sorted(glob.glob(f"{root}/{label}/*/*/result.json"))
    if not res:
        print(f"FAIL {label}: no trial result.json"); ok = False; continue
    r = json.load(open(res[-1])); t = res[-1].rsplit("/", 1)[0]
    exc = (r.get("exception_info") or {}).get("exception_type")
    rep = open(f"{t}/agent/package_repair.txt").read().strip() if glob.glob(f"{t}/agent/package_repair.txt") else ""
    sessions = {p.rsplit("/", 1)[1][:-6] for p in glob.glob(f"{t}/agent/sessions/projects/*/*.jsonl")}
    mine = [q for q in reqs if any(s in json.dumps(q.get("metadata")) for s in sessions)]
    started = bool((r.get("agent_execution") or {}).get("started_at"))
    good = exc is None and started and len(mine) > 0 and (want in rep if want else "version mismatch" not in rep)
    ok &= good
    print(f"{'PASS' if good else 'FAIL'} {label}: exception={exc} agent_started={started} requests={len(mine)}")
    print(f"  package_repair: {rep!r}")
print("ALL PASS" if ok else "SOME FAILED")
EOF
