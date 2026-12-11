#!/bin/bash
# Test opus_schedule.sh with a stand-in runner and checker in a temporary folder; uses no Opus. Run in the VM:
#   bash test_opus_schedule.sh            (with opus_schedule.sh in ~/lscb)
# The stand-in runner writes two trials per batch: the first reports a 5-hour reset already past, the second one far
# in the future. A "reset" step must read the first, so the whole test takes seconds; reading the second would wait
# for hours, and the 60-second timeout fails the case.
T=$(mktemp -d); mkdir -p "$T/jobs/opus" "$T/plans"; touch "$T/plans/p1.tsv" "$T/plans/p2.tsv"
cat > "$T/run_trials.py" <<'EOF'
import datetime as dt, json, os, sys, time
L = open("jobs/opus/ledger.jsonl", "a")
L.write('{"event": "runner_start"}\n')
now = time.time()
for k, reset in ((0, now - 1000), (1, now + 100000)):   # the first is past even with the 5-minute margin
    d = f"jobs/opus/o1x-{int(now * 1000)}-{k}"
    os.makedirs(d)
    fin = dt.datetime.fromtimestamp(now + k).astimezone().isoformat(timespec="seconds")
    json.dump({"finished": fin, "usage": {"rate_limit": {"five_hour": {"resetsAt": reset}}}}, open(d + "/status.json", "w"))
if os.environ.get("FAKE_STOP") and "p2" in sys.argv[1]:
    L.write('{"event": "runner_stopped"}\n')
L.write('{"event": "runner_end"}\n')
print("fake run", sys.argv[1:])
time.sleep(1.5)
EOF
cat > "$T/check_opus_trials.py" <<'EOF'
import os, sys; print("fake check"); sys.exit(1 if os.environ.get("FAKE_BADCHECK") else 0)
EOF
sed -e "s#cd ~/lscb#cd $T#" ~/lscb/opus_schedule.sh > "$T/s.sh"
STEPS="now:plans/p1.tsv:2 reset:plans/p2.tsv:5 reset:plans/p2.tsv:3"
for mode in ok FAKE_STOP FAKE_BADCHECK; do
  : > "$T/jobs/opus/ledger.jsonl"; rm -rf "$T/jobs/opus/o1x-"* "$T/jobs/opus-schedule.log" "$T/jobs/opus-runner.log"
  if [ $mode = ok ]; then (cd "$T" && timeout 60 bash s.sh $STEPS); else (cd "$T" && env $mode=1 timeout 60 bash s.sh $STEPS); fi
  echo "== $mode: exit $? (124 = timed out); batches run: $(grep -c 'fake run' "$T/jobs/opus-runner.log")"
  grep -v "fake check" "$T/jobs/opus-schedule.log" | cut -d" " -f4- | sed 's/^/   /'
done
echo "== bad step:"; (cd "$T" && timeout 10 bash s.sh now:plans/missing.tsv:2; echo "   exit $?")
rm -rf "$T"
