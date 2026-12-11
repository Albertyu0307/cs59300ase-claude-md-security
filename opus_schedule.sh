#!/bin/bash
# Overnight Opus schedule, as the user asked on 2026-12-10 ("let's also run the two additional tasks. Then, after the
# 5 hour window resets, run 5 of the tasks from part 1b. Then, once that window resets, run the 5 remaining tasks
# from 1b"). Runs in the VM, so it doesn't need a Claude Code session to drive it:
#   1. part 1a's last two tasks, as soon as no runner is running;
#   2. part 1b's first five tasks, 5 minutes after the 5-hour window that was current when step 1 began resets;
#   3. part 1b's other five tasks, 5 minutes after the window reported by step 2's last trial resets.
# Every batch uses --pause-at 0.90, so a batch that reaches 90% waits inside the runner for the reset, as before.
# After each batch it stops the schedule if the runner stopped itself (sign-in failure) or gave up on a trial, or if
# check_opus_trials.py finds a problem in any finished trial. Each batch's output goes to jobs/opus-runner.log;
# the schedule's own steps to jobs/opus-schedule.log.
#
#   tmux new -d -s opus-sched '~/lscb/opus_schedule.sh'
set -u
cd ~/lscb || exit 1
LOG=jobs/opus-schedule.log
LEDGER=jobs/opus/ledger.jsonl
say() { echo "$(date '+%F %T %Z') $*" >> "$LOG"; }

reset_at() {  # the 5-hour window's reset time (epoch seconds) reported by the most recently finished Opus trial
  python3 - <<'EOF'
import glob, json
best = None
for p in glob.glob("jobs/opus/o1*/status.json"):
    s = json.load(open(p))
    w = ((s.get("usage") or {}).get("rate_limit") or {}).get("five_hour") or {}
    if w.get("resetsAt") and (best is None or s["finished"] > best[0]):
        best = (s["finished"], int(w["resetsAt"]))
print(best[1] if best else 0)
EOF
}

wait_until() {  # epoch seconds; returns at once if already past
  say "waiting until $(date -d "@$1" '+%F %T %Z')"
  while [ "$(date +%s)" -lt "$1" ]; do sleep 60; done
}

batch() {  # plan, number of tasks
  local before rc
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

say "schedule started"
# The batch already running, if any. Anchored: only a process whose command line starts with this, not a shell
# whose command line merely contains it (found in testing, 2026-12-10).
while pgrep -f "^python3 run_trials.py" > /dev/null; do sleep 30; done
R1=$(reset_at)
say "5-hour window current now resets at $(date -d "@$R1" '+%F %T %Z')"
batch plans/set1a_opus_high.tsv 2
wait_until $((R1 + 300))
batch plans/set1b_opus_high.tsv 5
R2=$(reset_at)
wait_until $((R2 + 300))
batch plans/set1b_opus_high.tsv 5
say "schedule finished"
