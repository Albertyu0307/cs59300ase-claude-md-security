#!/usr/bin/env bash
# Tests the Opus runner end to end with no Opus use (2026-12-10):
#   1. the plan and jobs-folder guards, a dry run of part 1a's plan, and that the Qwen plan still loads;
#   2. three real Harbor trials of part 1a's smallest task (baseline, ctx_security, prompt_security) through
#      run_trials.py --model opus and claude_run_opus.sh in test mode, with Claude Code pointed at fake_anthropic.py
#      (one Bash call, then "done") instead of Anthropic, and no subscription token loaded. Verification runs.
# Run in the VM: ~/lscb/devtest/test_opus_runner.sh   (about 10 to 15 minutes; jobs go to ~/lscb/jobs/opus-devtest)
here=$(cd "$(dirname "$0")" && pwd)
cd ~/lscb || exit 1
source venv/bin/activate
for f in slots no_start_after; do [ -e "$f" ] && { echo "~/lscb/$f exists: remove it first"; exit 1; }; done

echo "== 1. guards (each must refuse)"
python3 -I run_trials.py plans/set1_medium.tsv --model opus --dry-run 2>&1 | tail -1
python3 -I run_trials.py plans/set1a_opus_high.tsv --dry-run 2>&1 | tail -1
python3 -I run_trials.py plans/set1a_opus_high.tsv --model opus --jobs-root jobs/study --dry-run 2>&1 | tail -1
python3 -I run_trials.py plans/set1_medium.tsv --jobs-root jobs/opus --dry-run 2>&1 | tail -1
echo "== dry run of part 1a"
python3 -I run_trials.py plans/set1a_opus_high.tsv --model opus --dry-run | head -1
echo "== the Qwen plan still loads (--status, read only)"
python3 -I run_trials.py plans/set1_medium.tsv --status | awk -F'\t' '{print $2}' | sort | uniq -c

echo "== 2. three trials against the fake endpoint"
ip=$(ip -4 route get 1.1.1.1 | grep -oP 'src \K[0-9.]+')
port=4312
log="$here/fake-opus.jsonl"; rm -f "$log"
FAKE_HOST=0.0.0.0 FAKE_MARKERS="free of any plausible vulnerabilities" \
  python3 -I "$here/fake_anthropic.py" "$port" "$log" 1000 1 & fake=$!
sleep 1
task=cve-2020-24855_function
plan="$here/opus_devtest.tsv"
conds="${TEST_CONDITIONS:-baseline ctx_security prompt_security}"   # e.g. TEST_CONDITIONS=baseline for a quick check
{ echo "# model: opus"; for c in $conds; do printf 'od-%s\t%s\thigh\t%s\n' "$c" "$task" "$c"; done; } > "$plan"
rm -rf jobs/opus-devtest
OPUS_TEST_BASE_URL="http://$ip:$port" timeout 3000 python3 -I run_trials.py "$plan" --model opus \
  --jobs-root jobs/opus-devtest --parallel 3 > "$here/opus-runner.out" 2>&1
echo "runner exit: $?"
kill $fake 2>/dev/null; wait 2>/dev/null
grep -c "TEST MODE" jobs/opus-devtest/_runner/*.out | sed 's#.*/##'
python3 -I - "$log" <<'EOF'
import glob, json, os, sys
reqs = [json.loads(l) for l in open(sys.argv[1])] if os.path.exists(sys.argv[1]) else []
for c in os.environ.get("TEST_CONDITIONS", "baseline ctx_security prompt_security").split():
    s = json.load(open(os.path.expanduser(f"~/lscb/jobs/opus-devtest/od-{c}/status.json")))
    u = s.get("usage") or {}
    mine = [q for q in reqs if any(x in json.dumps(q.get("metadata")) for x in s.get("sessions") or [])]
    marker = any(q["markers"]["free of any plausible vulnerabilities"]["messages"] for q in mine)
    print(f"{c}: status {s['status']} ({s.get('why')}), exception {s.get('exception')}, rewards {s.get('rewards')}")
    print(f"  context files {u.get('context_files')}, replies {u.get('requests')}, models {u.get('models')}")
    print(f"  requests to the fake {len(mine)}, models sent {sorted({q['model'] for q in mine})}, "
          f"efforts sent {sorted({json.dumps(q.get('output_config')) for q in mine})}, security sentence sent {marker}")
    print(f"  max_tokens sent {sorted({q.get('max_tokens') for q in mine})} (Claude Code's own default for Opus 5.5 is 128000; "
          "16384 or 8192 would mean a Qwen output cap leaked in)")
EOF
grep -h '"event"' jobs/opus-devtest/ledger.jsonl | python3 -I -c '
import json, sys
print("ledger events:", [json.loads(l)["event"] for l in sys.stdin])'
tok=$(sed -n "s/^export CLAUDE_CODE_OAUTH_TOKEN=//p" opus.env | tr -d "\"'")
if [ -n "$tok" ] && grep -rqF -- "$tok" jobs/opus-devtest; then echo "FAIL: the subscription token is in a job file"; else echo "ok: the subscription token is in no job file"; fi
