#!/usr/bin/env bash
# Usage: [JOBS_ROOT=jobs/...] after_run.sh <label>   (JOBS_ROOT defaults to jobs/test, as in claude_run.sh)
# Both key files are loaded only so that report.py can redact the keys and check that no job file contains them.
set -a; . ~/lscb/.env; [ -r ~/lscb/purdue.env ] && . ~/lscb/purdue.env; set +a
L="$1"
python3 ~/lscb/report.py "$L" 2>&1 | grep -vE '^  (environment_setup|agent_setup|agent_execution|verifier) s:$' | grep -E '^(trials|reward|exception|total s|  [a-z_]+ s:|assistant|tools used|system events|thinking:|result:|result usage|modelUsage|final text|mentions|files containing|init)' | sed -E "s/'tools': \[[^]]*\]/'tools': [..]/"
cd ~/lscb/${JOBS_ROOT:-jobs/test}/$L || exit 1
T=$(ls -d */*/ | head -1)
echo "--- command"; grep -oE 'claude --verbose --output-format=stream-json( --effort [a-z]+)? --max-turns [0-9]+ --disallowedTools [A-Za-z,]+' "$T"trial.log | head -1
M=~/lscb/measurements/$L
echo "peak_used_mb=$(awk '{print $2}' $M.mem | sort -n | tail -1)"
awk '{print $2, $3, $4, $5, $6}' $M.stats | sort -k3 -h | tail -1 | cut -c1-100
