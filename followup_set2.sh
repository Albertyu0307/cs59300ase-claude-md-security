#!/usr/bin/env bash
# Follow-up run of Set 2 (set up 2026-11-15, about 20:55, after the user was told it would start by itself).
# s2-17 baseline and ctx_security were archived for rerun after the batch started at 18:24:10 had fixed its queue:
# a 54-minute laptop suspend (19:45:40 to 20:39:15) used up their agent time limit. The running batch won't rerun them.
# This waits for tmux `runner` and then `canary` to end, and starts the same runner command and the canary again.
# The runner picks up every Set 2 trial still pending at that moment; ok and unknown trials are skipped.
cd ~/lscb || exit 1
log=jobs/study-runner.log
while tmux has-session -t runner 2>/dev/null; do sleep 60; done
while tmux has-session -t canary 2>/dev/null; do sleep 10; done
if [ -e no_start_after ] || [ -e slots ]; then
  echo "$(date -Is) followup: not started, a gate file (no_start_after or slots) exists" | tee -a "$log"; exit 1
fi
pending=$(source venv/bin/activate && python3 run_trials.py plans/set2_medium.tsv --jobs-root jobs/study --dry-run | head -1)
echo "$(date -Is) followup: $pending" | tee -a "$log"
case "$pending" in "would run 0 "*) exit 0 ;; esac
tmux new-session -d -s runner "cd ~/lscb && source venv/bin/activate && python3 run_trials.py plans/set2_medium.tsv --jobs-root jobs/study --parallel 3 --max-attempts 8 2>&1 | tee -a jobs/study-runner.log"
sleep 15   # the canary exits at once if it finds no runner
tmux new-session -d -s canary "cd ~/lscb && python3 canary_slots.py plans/set2_medium.tsv 2>&1 | tee -a jobs/canary.log"
echo "$(date -Is) followup: runner and canary started" | tee -a "$log"
