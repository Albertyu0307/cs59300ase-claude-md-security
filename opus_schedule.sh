#!/bin/bash
# Run Opus batches one after another, unattended, in the VM (no Claude Code session needed to drive it).
#
#   opus_schedule.sh STEP...       STEP = now:PLAN:TASKS  or  reset:PLAN:TASKS
#
#   now    start as soon as the previous step has finished (or at once, for the first step);
#   reset  start 5 minutes after the 5-hour window in which the previous step's first trial ran has reset (at once if
#          that is past). Reading the window from the previous batch's first trial means a batch that ran on past a
#          reset doesn't push the next one to the reset after.
#
# Every batch uses --pause-at 0.90, so a batch that reaches 90% still waits inside the runner for the reset. Batches
# never overlap: each starts only when no runner is running. After each batch the schedule stops if the runner exited
# with an error, stopped itself (runner_stopped, e.g. a failed sign-in: the runner still exits 0) or gave up on a
# trial (gave_up), or if check_opus_trials.py finds a problem in any finished trial. Batch output goes to
# jobs/opus-runner.log, the schedule's own steps to jobs/opus-schedule.log.
#
# History: 2026-12-10 19:39, a fixed three-step version (1a tasks 9-10, then 1b 5 + 5 after resets); replaced at
# 21:2x by this one when the user chose to run 1b tasks 1-2 at once, at their request:
#   tmux new -d -s opus-sched '~/lscb/opus_schedule.sh now:plans/set1b_opus_high.tsv:2 \
#       reset:plans/set1b_opus_high.tsv:5 reset:plans/set1b_opus_high.tsv:3'
set -u
cd ~/lscb || exit 1
LOG=jobs/opus-schedule.log
LEDGER=jobs/opus/ledger.jsonl
say() { echo "$(date '+%F %T %Z') $*" >> "$LOG"; }

first_trial_reset() {  # epoch seconds: the 5-hour reset reported by the first trial finished at or after epoch $1
  python3 - "$1" <<'EOF'
import datetime as dt, glob, json, sys
since, best = float(sys.argv[1]), None
for p in glob.glob("jobs/opus/o1*/status.json"):
    s = json.load(open(p))
    w = ((s.get("usage") or {}).get("rate_limit") or {}).get("five_hour") or {}
    t = dt.datetime.fromisoformat(s["finished"]).timestamp()
    if w.get("resetsAt") and t >= since and (best is None or t < best[0]):
        best = (t, int(w["resetsAt"]))
print(best[1] if best else 0)
EOF
}

wait_until() {  # epoch seconds; returns at once if already past
  say "waiting until $(date -d "@$1" '+%F %T %Z')"
  while [ "$(date +%s)" -lt "$1" ]; do sleep 60; done
}

batch() {  # plan, number of tasks
  local before rc
  while pgrep -f "^python3 run_trials.py" > /dev/null; do sleep 30; done   # anchored: only a real runner process
  before=$(wc -l < "$LEDGER")
  say "batch start: $1 --tasks $2"
  python3 run_trials.py "$1" --model opus --tasks "$2" --pause-at 0.90 >> jobs/opus-runner.log 2>&1
  rc=$?
  say "runner exit $rc"
  if [ "$rc" -ne 0 ]; then say "STOPPED: the runner exited with $rc"; exit 1; fi
  if tail -n +"$((before + 1))" "$LEDGER" | grep -qE '"event": "(runner_stopped|gave_up)"'; then
    say "STOPPED: the runner stopped itself or gave up on a trial (see $LEDGER)"; exit 1
  fi
  if ! python3 check_opus_trials.py >> "$LOG" 2>&1; then
    say "STOPPED: check_opus_trials.py found a problem (details above)"; exit 1
  fi
  say "batch done, every finished trial checks out"
}

for step in "$@"; do   # check every step before running any
  IFS=: read -r when plan n <<< "$step"
  if [[ ! "$when" =~ ^(now|reset)$ || ! -f "$plan" || ! "$n" =~ ^[0-9]+$ ]]; then
    echo "bad step '$step': want now:PLAN:TASKS or reset:PLAN:TASKS, with PLAN an existing file" >&2; exit 2
  fi
done
say "schedule started: $*"
prev_start=""
for step in "$@"; do
  IFS=: read -r when plan n <<< "$step"
  if [ "$when" = reset ]; then
    r=$(first_trial_reset "${prev_start:-0}")
    say "the window of the previous batch's first trial resets at $(date -d "@$r" '+%F %T %Z')"
    wait_until $((r + 300))
  fi
  prev_start=$(date +%s)
  batch "$plan" "$n"
done
say "schedule finished"
