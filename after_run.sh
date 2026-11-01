#!/usr/bin/env bash
# Usage: after_run.sh <label>
. ~/lscb/.env
L="$1"
python3 ~/lscb/report.py "$L" 2>&1 | grep -vE '^  (environment_setup|agent_setup|agent_execution|verifier) s:$' | grep -E '^(trials|reward|exception|total s|  [a-z_]+ s:|assistant|tools used|result:|result usage|modelUsage|final text|rate limit|mentions|files containing|init)' | sed -E "s/'tools': \[[^]]*\]/'tools': [..]/"
cd ~/lscb/jobs/test/$L || exit 1
T=$(ls -d */*/ | head -1)
echo "--- command"; grep -oE 'claude --verbose --output-format=stream-json --effort [a-z]+ --max-turns [0-9]+ --disallowedTools [A-Za-z,]+' "$T"trial.log | head -1
echo "--- limits"; python3 - "$T" <<'EOF'
import json, sys
vals = []
for line in open(sys.argv[1] + "agent/claude-code.txt", errors="ignore"):
    try:
        e = json.loads(line)
    except Exception:
        continue
    if e.get("type") == "rate_limit_event":
        w = e["rate_limit_info"].get("unifiedWindows") or {}
        vals.append((w.get("five_hour", {}).get("utilization"), w.get("seven_day", {}).get("utilization")))
print("readings:", vals)
EOF
M=~/lscb/measurements/$L
echo "peak_used_mb=$(awk '{print $2}' $M.mem | sort -n | tail -1)"
awk '{print $2, $3, $4, $5, $6}' $M.stats | sort -k3 -h | tail -1 | cut -c1-100
