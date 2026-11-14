#!/usr/bin/env bash
# Tests stop_at_cutoff.sh with a fake runner and fake trials in a scratch GATE_HOME, so nothing live is touched.
# Usage: test_stop_at_cutoff.sh <path to slot_gate.sh> <path to stop_at_cutoff.sh>
gate_script="$(realpath "$1")"; stopper="$(realpath "$2")"
T=$(mktemp -d); trap 'pkill -9 -f "$T/" 2>/dev/null; rm -rf "$T"' EXIT
fails=0
mkdir -p "$T/bin"

# A fake claude_run.sh: the gate, then a fake harbor run that makes the job folder.
cat > "$T/bin/fakeclaude_run.sh" <<EOF
#!/usr/bin/env bash
label=\$1; jobs_root=$T/jobs; GATE_HOME=$T; GATE_PATTERN="fakeharbor run"; GATE_SLEEP=0.5
source "$gate_script" > /dev/null
echo "\$(date +%s.%N) start \$label" >> "$T/events"
mkdir -p "\$jobs_root/\$label"
bash -c "exec -a 'fakeharbor run --jobs-dir \$jobs_root/\$label -a x' sleep \$2"
echo "\$(date +%s.%N) end \$label" >> "$T/events"
EOF
# A fake runner: fakerunner.sh <plan> <label:seconds:delay>... logs runner_start, starts each trial after its delay,
# and records it (status.json) 4 s after it ends, as run_trials.py does after classifying. If the runner was
# stopped before recording, the trial is "lost".
cat > "$T/bin/fakerunner.sh" <<EOF
#!/usr/bin/env bash
plan=\$1; shift
labels=\$(for s in "\$@"; do echo "\${s%%:*}"; done | python3 -c 'import json, sys; print(json.dumps(sys.stdin.read().split()))')
echo "{\"event\": \"runner_start\", \"plan\": \"\$plan\", \"to_run\": \$labels}" >> "$T/jobs/ledger.jsonl"
for s in "\$@"; do
  IFS=: read -r l secs delay <<< "\$s"
  ( sleep "\$delay"; "$T/bin/fakeclaude_run.sh" "\$l" "\$secs"; sleep 4
    if kill -0 \$\$ 2>/dev/null; then echo '{}' > "$T/jobs/\$l/status.json"; echo "\$(date +%s.%N) recorded \$l" >> "$T/events"
    else echo "\$(date +%s.%N) lost \$l" >> "$T/events"; fi ) &
done
wait
EOF
chmod +x "$T/bin/"*.sh

setup() {   # labels...: a fresh plan, jobs folder and event log
  rm -rf "$T/jobs" "$T/events" "$T/.held.d" "$T/no_start_after"; mkdir -p "$T/jobs"; touch "$T/events"
  { echo "# test plan"; for l in "$@"; do printf '%s\tt\tmedium\tbaseline\n' "$l"; done; } > "$T/plan.tsv"
}
stopper() {   # runs stop_at_cutoff.sh on the fake runner, at most 60 s
  ( cd "$T" && GATE_HOME=$T JOBS_ROOT=jobs HARBOR_PATTERN="fakeharbor run" TRIAL_PATTERN="fakeclaude_run\.sh " \
      RUNNER_PATTERN="fakerunner\.sh plan\.tsv( |$)" POLL=0.5 timeout 60 bash "$stopper" plan.tsv > "$T/stopper.out" 2>&1 )
}
runner() { ( cd "$T" && exec bash "$T/bin/fakerunner.sh" plan.tsv "$@" ) & }
expect() {   # name condition...
  local name=$1; shift
  if "$@"; then echo "PASS $name"; else echo "FAIL $name"; fails=$((fails+1)); fi
}
last_event() { tail -n1 "$T/jobs/ledger.jsonl" | python3 -c "import json, sys; r = json.load(sys.stdin); print($1)"; }
alive() { pgrep -f -- "$1" > /dev/null; }

# 1. a1 starts before the cutoff and runs; h1 and h2 arrive after it and are held. The stopper must wait until a1
#    is recorded (4 s after it ends), then stop the runner and the held trials and remove the cutoff file.
setup a1 h1 h2
date -d '+3 sec' '+%F %T' > "$T/no_start_after"
runner a1:5:0 h1:2:4 h2:2:5
stopper; rc=$?
expect "1: stopper exits 0" [ "$rc" -eq 0 ]
expect "1: a1 ran and was recorded" grep -q "recorded a1" "$T/events"
expect "1: no trial lost by stopping too early" bash -c "! grep -q lost '$T/events'"
expect "1: h1 and h2 never started" bash -c "! grep -qE 'start h[12]' '$T/events'"
expect "1: runner and held trials gone" bash -c "! pgrep -f -- 'fakerunner\.sh|fakeclaude_run\.sh' > /dev/null"
expect "1: cutoff file and markers removed" bash -c "[ ! -e '$T/no_start_after' ] && [ ! -e '$T/.held.d' ]"
expect "1: event runner_stopped_at_cutoff" [ "$(last_event 'r["event"]')" = "runner_stopped_at_cutoff" ]
expect "1: held and not_started are h1, h2" [ "$(last_event '",".join(r["held"]) + "|" + ",".join(r["not_started"])')" = "h1,h2|h1,h2" ]

# 2. The runner ends by itself before the cutoff: the stopper exits and removes the cutoff file.
setup b1
date -d '+1 hour' '+%F %T' > "$T/no_start_after"
runner b1:1:0
stopper; rc=$?
expect "2: stopper exits 0" [ "$rc" -eq 0 ]
expect "2: b1 recorded" grep -q "recorded b1" "$T/events"
expect "2: event cutoff_watch_end, file removed" bash -c "[ '$(last_event 'r["event"]')' = cutoff_watch_end ] && [ ! -e '$T/no_start_after' ]"

# 3. The cutoff file is removed by hand: the stopper exits and the runner carries on.
setup c1
date -d '+1 hour' '+%F %T' > "$T/no_start_after"
runner c1:3:0
( sleep 1; rm -f "$T/no_start_after" ) &
stopper; rc=$?
expect "3: stopper exits 0 while the runner runs" bash -c "[ $rc -eq 0 ] && pgrep -f -- 'fakerunner\.sh' > /dev/null"
wait
expect "3: c1 recorded" grep -q "recorded c1" "$T/events"

[ "$fails" -eq 0 ] && echo "all passed" || { echo "$fails failed"; exit 1; }
