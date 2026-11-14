#!/usr/bin/env bash
# stop_at_cutoff.sh <plan> (added 2026-11-14). Companion to the start cutoff in slot_gate.sh (~/lscb/no_start_after).
# Run it in tmux beside the batch runner for <plan>, given as run_trials.py was given it. After the cutoff, trials the
# runner picks wait at the gate without starting, so the runner never ends by itself. This script waits until the
# runner has nothing left but held trials, then stops the runner and the held trials, logs the trials that were not
# started (they stay pending for a later run) and removes no_start_after, so later runs are not held.
# "Nothing left" must hold at 3 checks in a row: no harbor run, every claude_run.sh held at the gate, and every
# trial of the plan that has a job folder recorded (status.json), so a finished trial is never cut off while the
# runner records it. If the runner ends first, or no_start_after is removed, it just exits (removing the file in the
# first case). The settings below exist for devtest/test_stop_at_cutoff.sh.
GATE_HOME="${GATE_HOME:-$HOME/lscb}"
JOBS_ROOT="${JOBS_ROOT:-jobs/study}"
HARBOR_PATTERN="${HARBOR_PATTERN:-venv/bin/harbor run}"
TRIAL_PATTERN="${TRIAL_PATTERN:-/claude_run\.sh }"
POLL="${POLL:-60}"
plan="${1:?usage: stop_at_cutoff.sh <plan file, as given to run_trials.py>}"
RUNNER_PATTERN="${RUNNER_PATTERN:-^python3 run_trials\.py $plan( |$)}"
cd "$GATE_HOME" || exit 1
[ -r "$plan" ] || { echo "no plan file $plan" >&2; exit 1; }

note() {   # event key=value ...; a value starting with [ or { is JSON. Appended to the ledger and printed.
  python3 -c '
import json, sys, datetime as dt
rec = {"t": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "event": sys.argv[1]}
for kv in sys.argv[2:]:
    k, v = kv.split("=", 1)
    rec[k] = json.loads(v) if v[:1] in "[{" else v
print(json.dumps(rec))' "$@" | tee -a "$JOBS_ROOT/ledger.jsonl"
}

cutoff_passed() {   # the same test as slot_gate.sh
  local s c
  s=$(cat no_start_after 2>/dev/null)
  [ -n "$s" ] || return 1
  c=$(date -d "$s" +%s 2>/dev/null) || return 1
  [ "$(date +%s)" -ge "$c" ]
}

held_pids() {   # PIDs of trials held at the gate whose shell is alive
  local f p
  for f in .held.d/*; do
    [ -e "$f" ] || continue
    p=$(cat "$f" 2>/dev/null)
    kill -0 "$p" 2>/dev/null && echo "$p"
  done
}

idle() {   # true if the runner has nothing left but held trials
  local p l held
  pgrep -af -- "$HARBOR_PATTERN" | grep -q -- "--jobs-dir" && return 1
  held=" $(held_pids | tr '\n' ' ')"
  for p in $(pgrep -f -- "$TRIAL_PATTERN"); do
    [[ "$held" == *" $p "* ]] || return 1
  done
  while IFS=$'\t' read -r l _; do
    [ -z "$l" ] || [[ "$l" == \#* ]] && continue
    [ -d "$JOBS_ROOT/$l" ] && [ ! -e "$JOBS_ROOT/$l/status.json" ] && return 1
  done < "$plan"
  return 0
}

not_started() {   # JSON list: trials of the runner's last start for this plan that have no recorded result
  python3 -c '
import json, os, sys
ledger, plan, root = sys.argv[1:4]
start = None
for line in open(ledger):
    try:
        r = json.loads(line)
    except ValueError:
        continue
    if r.get("event") == "runner_start" and r.get("plan") == plan:
        start = r
labels = (start or {}).get("to_run", [])
print(json.dumps([l for l in labels if not os.path.exists(os.path.join(root, l, "status.json"))]))' \
    "$JOBS_ROOT/ledger.jsonl" "$plan" "$JOBS_ROOT"
}

note cutoff_watch_start "plan=$plan" "no_start_after=$(cat no_start_after 2>/dev/null)" >/dev/null
echo "watching the runner for $plan; start cutoff $(cat no_start_after 2>/dev/null) ($(date -Is))"
settled=0
while sleep "$POLL"; do
  rpid=$(pgrep -f -- "$RUNNER_PATTERN" | head -n1)
  if [ -z "$rpid" ]; then
    rm -f no_start_after
    note cutoff_watch_end "plan=$plan" "why=the runner ended by itself; no_start_after removed"
    exit 0
  fi
  if [ ! -e no_start_after ]; then
    note cutoff_watch_end "plan=$plan" "why=no_start_after was removed, the runner goes on"
    exit 0
  fi
  if cutoff_passed && idle; then settled=$((settled + 1)); else settled=0; fi
  [ "$settled" -ge 3 ] || continue
  # The runner's children are its trials' claude_run.sh shells, all held (or one just picked, which the gate would
  # hold). Kill the runner first so it picks nothing more, then them; the cutoff file goes only once they are gone.
  kids=$(pgrep -P "$rpid")
  kill "$rpid"
  for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$rpid" 2>/dev/null || break; sleep 1; done
  kill -0 "$rpid" 2>/dev/null && kill -9 "$rpid"
  held=()
  for f in .held.d/*; do [ -e "$f" ] && held+=("$(basename "$f")"); done
  for p in $kids $(held_pids); do pkill -9 -P "$p" 2>/dev/null; kill -9 "$p" 2>/dev/null; done
  sleep 2
  held_json=$(printf '%s\n' "${held[@]}" | python3 -c 'import json, sys; print(json.dumps(sys.stdin.read().split()))')
  left=$(for p in $kids $(held_pids); do kill -0 "$p" 2>/dev/null && echo "$p"; done)
  if [ -n "$left" ]; then
    note runner_stopped_at_cutoff "plan=$plan" "held=$held_json" "not_started=$(not_started)" \
      "why=runner stopped, but processes $(echo $left) survived; no_start_after kept so they stay held"
    exit 1
  fi
  rm -rf .held.d no_start_after
  note runner_stopped_at_cutoff "plan=$plan" "held=$held_json" "not_started=$(not_started)" \
    "why=start cutoff passed and only held trials were left; not_started stay pending for a later run"
  exit 0
done
