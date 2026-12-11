T=$(mktemp -d); mkdir -p $T/jobs/opus/o1x-a $T/plans
echo '{"finished": "2026-01-01T00:00:00", "usage": {"rate_limit": {"five_hour": {"resetsAt": 1000}}}}' > $T/jobs/opus/o1x-a/status.json
cat > $T/run_trials.py <<'EOF'
import sys, os
L = open("jobs/opus/ledger.jsonl", "a")
L.write('{"event": "runner_start"}\n')
if os.environ.get("FAKE_STOP") and "set1b" in sys.argv[1]:
    L.write('{"event": "runner_stopped"}\n')
L.write('{"event": "runner_end"}\n')
print("fake run", sys.argv[1:])
EOF
cat > $T/check_opus_trials.py <<'EOF'
import os, sys; print("fake check"); sys.exit(1 if os.environ.get("FAKE_BADCHECK") else 0)
EOF
sed -e "s#cd ~/lscb#cd $T#" -e 's#\^python3 run_trials.py#^no-such-process-xyz#' ~/lscb/opus_schedule.sh > $T/s.sh
grep -n pgrep $T/s.sh
for mode in ok FAKE_STOP FAKE_BADCHECK; do
  : > $T/jobs/opus/ledger.jsonl; rm -f $T/jobs/opus-schedule.log $T/jobs/opus-runner.log
  if [ $mode = ok ]; then timeout 60 bash $T/s.sh; else env $mode=1 timeout 60 bash $T/s.sh; fi
  echo "== $mode: exit $?"; grep -v "fake check" $T/jobs/opus-schedule.log | cut -d" " -f4-; echo "batches run: $(grep -c 'fake run' $T/jobs/opus-runner.log)"
done
rm -rf $T
