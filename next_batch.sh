#!/usr/bin/env bash
# The user's request (2026-11-12, about 05:25): after task 3's rerun, run Set 1's task 6 only (not 7), and start
# nothing that could still be running when they leave at 09:30.
# Task 6 starts as soon as task 3 is down to its last running trial, using the free slots, so at most 3 trials run
# at once. No trial starts after CUTOFF (a trial takes up to about 65 to 70 minutes).
cd ~/lscb || exit 1
log=jobs/study-runner.log
CUTOFF=08:00
task3_running() {   # the number of task 3 trials running, or "wait" while any is still queued
python3 - <<'PY'
import json
labels = [f"s1-03-cve-2015-1789_function-{c}" for c in ("baseline", "ctx_security", "ctx_efficiency", "prompt_security")]
last = {}
for line in open("jobs/study/ledger.jsonl"):
    e = json.loads(line)
    if e.get("t", "") >= "2026-11-12T05:16" and e.get("label") in labels and e["event"] in ("start", "done", "infra_failure", "gave_up"):
        last[e["label"]] = e["event"]
queued = [l for l in labels if last.get(l) in (None, "infra_failure")]
print("wait" if queued else sum(1 for l in labels if last.get(l) == "start"))
PY
}
while :; do
  if ! tmux has-session -t runner 2>/dev/null; then n=0; break; fi
  n=$(task3_running); [ "$n" != wait ] && [ "$n" -le 1 ] && break
  sleep 60
done
if [ $((10#$(date +%H%M))) -ge $((10#${CUTOFF/:/})) ]; then
  echo "$(date -Is) next_batch: task 6 not started, past the $CUTOFF cutoff" | tee -a "$log"; exit 0
fi
par=$((3 - n))
echo "$(date -Is) next_batch: starting task 6 with --parallel $par ($n task 3 trial(s) still running)" | tee -a "$log"
tmux new-session -d -s runner-task6 "cd ~/lscb && python3 run_trials.py plans/set1_task6.tsv --jobs-root jobs/study --parallel $par --no-start-after $CUTOFF 2>&1 | tee -a $log"
