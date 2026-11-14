#!/usr/bin/env bash
# Runs plans/reruns_db_env.tsv beside the Set 2 batch. slot_gate.sh keeps the total at 3 trials and lets these go
# first; when this runner ends, the gate files are removed and the batch carries on alone (2026-11-14).
cd ~/lscb || exit 1
source venv/bin/activate
python3 run_trials.py plans/reruns_db_env.tsv --jobs-root jobs/study --parallel 3 --max-attempts 8 2>&1 | tee -a jobs/reruns-runner.log
rm -f ~/lscb/slots.first ~/lscb/slots
echo "{\"t\": \"$(date -Is)\", \"event\": \"slot_gate_off\"}" | tee -a jobs/reruns-runner.log
