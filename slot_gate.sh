# slot_gate.sh: sourced by claude_run.sh just before a trial starts (added 2026-11-14).
# Lets a second runner, for example one for reruns, share the VM with a running batch without exceeding the
# trial limit. It does nothing unless $GATE_HOME/slots exists (GATE_HOME defaults to ~/lscb). Files:
#   slots        the most trials to run at once across all runners, for example 3
#   slots.first  optional, one label per line. Trials not listed wait while a listed trial has neither finished
#                (status.json) nor started, so listed trials take the next free slots.
#   no_start_after  optional start cutoff, any time `date -d` reads, for example "2026-11-15 06:00" (added
#                2026-11-14). Once it has passed, a trial arriving here does not start: it waits, recorded in
#                .held.d/<label> with its PID, until the file is removed (then it goes on as usual) or
#                stop_at_cutoff.sh stops the runner. Independent of the slots file, and a trial still waiting
#                for a slot when the cutoff passes is held too.
# canary_slots.py may rewrite slots (1 or 3) while Purdue returns empty replies.
# Trials begun before the gate existed are counted by their harbor process. Needs $label and $jobs_root.
GATE_HOME="${GATE_HOME:-$HOME/lscb}"
GATE_PATTERN="${GATE_PATTERN:-venv/bin/harbor run}"
gate_dir="$GATE_HOME/.slots.d"

gate_cutoff_passed() {   # true once the time in no_start_after has passed; a missing, empty or unreadable file never holds
  local s c
  s=$(cat "$GATE_HOME/no_start_after" 2>/dev/null)
  [ -n "$s" ] || return 1
  c=$(date -d "$s" +%s 2>/dev/null) || return 1
  [ "$(date +%s)" -ge "$c" ]
}

gate_hold() {   # wait here while the start cutoff has passed, recorded in .held.d/<label>
  mkdir -p "$GATE_HOME/.held.d"
  echo $$ > "$GATE_HOME/.held.d/$label"
  echo "slot_gate: $label held, past the start cutoff $(cat "$GATE_HOME/no_start_after" 2>/dev/null) ($(date -Is))"
  while gate_cutoff_passed; do sleep "${GATE_SLEEP:-15}"; done
  rm -f "$GATE_HOME/.held.d/$label"
  echo "slot_gate: $label released, start cutoff removed ($(date -Is))"
}

gate_cutoff_passed && gate_hold

gate_alive() {   # a token file whose shell is still running
  [ -e "$1" ] && kill -0 "$(cat "$1" 2>/dev/null)" 2>/dev/null
}

gate_running() {   # trials running now: gated ones by token, others by their harbor process
  local n=0 f l
  for f in "$gate_dir"/*; do gate_alive "$f" && n=$((n+1)); done
  for l in $(pgrep -af -- "$GATE_PATTERN" | grep -oP -- '--jobs-dir \S*/\K[^ /]+'); do
    gate_alive "$gate_dir/$l" || n=$((n+1))
  done
  echo "$n"
}

gate_first_waiting() {   # true if a listed trial has neither finished nor started
  local l
  [ -e "$GATE_HOME/slots.first" ] || return 1
  while read -r l; do
    [ -n "$l" ] || continue
    [ -e "$jobs_root/$l/status.json" ] && continue
    gate_alive "$gate_dir/$l" && continue
    pgrep -af -- "$GATE_PATTERN" | grep -qP -- "--jobs-dir \S*/\Q$l\E( |$)" && continue
    return 0
  done < "$GATE_HOME/slots.first"
  return 1
}

if [ -e "$GATE_HOME/slots" ]; then
  mkdir -p "$gate_dir"
  exec 9>"$GATE_HOME/.slots.lock"
  gate_waited=0
  while [ -e "$GATE_HOME/slots" ]; do
    gate_cutoff_passed && gate_hold   # a trial still waiting for a slot at the cutoff never starts (added 2026-11-14)
    flock 9
    gate_max=$(cat "$GATE_HOME/slots" 2>/dev/null); gate_max=${gate_max:-3}
    if ! gate_cutoff_passed && [ "$(gate_running)" -lt "$gate_max" ] &&
       { grep -qxF -- "$label" "$GATE_HOME/slots.first" 2>/dev/null || ! gate_first_waiting; }; then
      echo $$ > "$gate_dir/$label"
      trap 'rm -f "$gate_dir/$label"' EXIT
      flock -u 9
      break
    fi
    flock -u 9
    [ "$gate_waited" -eq 0 ] && echo "slot_gate: $label waiting for a slot ($(date -Is))"
    gate_waited=1
    sleep "${GATE_SLEEP:-15}"
  done
  exec 9>&-
  [ "$gate_waited" -eq 1 ] && echo "slot_gate: $label starting ($(date -Is))"
fi
