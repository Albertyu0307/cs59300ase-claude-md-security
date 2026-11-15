#!/usr/bin/env bash
# Tests slot_gate.sh with fake trials ("fakeharbor run" processes that sleep), in a scratch GATE_HOME, so a live
# batch is not affected. Usage: test_slot_gate.sh <path to slot_gate.sh>
gate_script="$(realpath "$1")"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
fails=0

fake_harbor() {   # label seconds: a process whose command line looks like a harbor run for that label
  bash -c "exec -a 'fakeharbor run --jobs-dir $T/jobs/$1 -a x' sleep $2"
}
old_trial() {     # a trial begun before the gate existed: no gate, just a harbor process
  ( echo "$(date +%s.%N) start $1" >> "$T/events"; fake_harbor "$1" "$2"
    echo "$(date +%s.%N) end $1" >> "$T/events" ) &
}
gated_trial() {   # label seconds: what claude_run.sh does, the gate then the harbor run
  ( label=$1 jobs_root=$T/jobs GATE_HOME=$T GATE_PATTERN="fakeharbor run" GATE_SLEEP=0.5
    source "$gate_script" > /dev/null
    echo "$(date +%s.%N) start $label" >> "$T/events"; fake_harbor "$label" "$2"
    mkdir -p "$jobs_root/$label"; echo '{}' > "$jobs_root/$label/status.json"
    echo "$(date +%s.%N) end $label" >> "$T/events" ) &
}
check() {         # name min_peak max_peak expected_start_order ("-" to skip the order)
  local name=$1 lo=$2 hi=$3 want=$4
  wait
  local peak order tokens
  peak=$(sort -n "$T/events" | awk '$2=="start"{n++} $2=="end"{n--} n>m{m=n} END{print m+0}')
  order=$(sort -n "$T/events" | awk '$2=="start"{print $3}' | tr '\n' ' ' | sed 's/ $//')
  tokens=$(ls "$T/.slots.d" "$T/.held.d" 2>/dev/null | grep -vc -e '^$' -e ':$')
  if [ "$peak" -ge "$lo" ] && [ "$peak" -le "$hi" ] && { [ "$want" = "-" ] || [ "$order" = "$want" ]; } && [ "$tokens" -eq 0 ]
  then echo "PASS $name (peak $peak, order $order)"
  else echo "FAIL $name (peak $peak, want $lo..$hi; order '$order', want '$want'; tokens left $tokens)"; fails=$((fails+1)); fi
  rm -rf "$T/events" "$T/jobs" "$T/.slots.d" "$T/slots" "$T/slots.first" "$T/.held.d" "$T/no_start_after"
}

# 1. Without the slots file the gate does nothing: all four run at once.
for l in a b c d; do gated_trial $l 2; done
check "no slots file, no gate" 4 4 -

# 2. Three trials begun before the gate hold all slots; six gated trials wait for them and never exceed 3.
echo 3 > "$T/slots"
old_trial o1 2; old_trial o2 3; old_trial o3 4; sleep 0.3
for l in n1 n2 n3 n4 n5 n6; do gated_trial $l 1.5; sleep 0.1; done
check "cap counts trials begun before the gate" 3 3 -

# 3. Listed trials go first: m1 arrives before p1 and p2 but starts after both.
echo 3 > "$T/slots"; printf 'p1\np2\n' > "$T/slots.first"
old_trial o1 3; sleep 0.1; old_trial o2 3; sleep 0.3
gated_trial m1 2; sleep 0.5; gated_trial p1 2; sleep 0.5; gated_trial p2 2
check "listed trials take the free slots first" 3 3 "o1 o2 p1 p2 m1"

# 4. Once every listed trial has started, others may use free slots while it runs.
echo 3 > "$T/slots"; printf 'p1\n' > "$T/slots.first"
gated_trial m1 4; sleep 0.3; gated_trial p1 4; sleep 1.2; gated_trial m2 3
check "others use free slots once listed trials have started" 3 3 "p1 m1 m2"

# 5. A listed trial that finished no longer holds others back.
echo 3 > "$T/slots"; printf 'p1\n' > "$T/slots.first"
mkdir -p "$T/jobs/p1"; echo '{}' > "$T/jobs/p1/status.json"
gated_trial m1 1
check "finished listed trials do not block" 1 1 "m1"

# 6. Removing the slots file releases waiting trials.
echo 1 > "$T/slots"
gated_trial w1 3; sleep 0.3; gated_trial w2 1; sleep 1; rm -f "$T/slots"
check "removing the slots file releases waiting trials" 2 2 "w1 w2"

# 7. A dead shell's token is ignored.
echo 1 > "$T/slots"; mkdir -p "$T/.slots.d"; echo 999999 > "$T/.slots.d/ghost"
gated_trial g1 1; wait; rm -f "$T/.slots.d/ghost"
check "stale tokens are ignored" 1 1 "g1"

# 8. After the start cutoff a trial is held, recorded in .held.d, and goes on once the cutoff file is removed.
date -d '-1 min' '+%F %T' > "$T/no_start_after"
gated_trial c1 1; sleep 2
if grep -qs "start c1" "$T/events" || [ ! -e "$T/.held.d/c1" ]; then
  echo "FAIL the cutoff holds a trial (started, or no .held.d marker)"; fails=$((fails+1))
else echo "PASS the cutoff holds a trial (marker present, not started after 2 s)"; fi
rm -f "$T/no_start_after"
check "removing the cutoff releases the held trial" 1 1 "c1"

# 9. A cutoff still in the future, an empty file and an unreadable time do not hold.
date -d '+1 hour' '+%F %T' > "$T/no_start_after"; gated_trial f1 1
check "a future cutoff does not hold" 1 1 "f1"
: > "$T/no_start_after"; gated_trial e1 1
check "an empty cutoff file does not hold" 1 1 "e1"
echo "not a time" > "$T/no_start_after"; gated_trial u1 1
check "an unreadable cutoff does not hold" 1 1 "u1"

# 10. A trial already waiting for a slot when the cutoff passes is held, and does not take the slot freed after it.
echo 1 > "$T/slots"
old_trial o1 3; sleep 0.3
date -d '+2 sec' '+%F %T' > "$T/no_start_after"
gated_trial w1 1; sleep 4.5   # the cutoff passes at 1-2 s, o1 ends at about 3.3 s
if grep -qs "start w1" "$T/events" || [ ! -e "$T/.held.d/w1" ]; then
  echo "FAIL a trial waiting for a slot is held at the cutoff (started, or no marker)"; fails=$((fails+1))
else echo "PASS a trial waiting for a slot is held at the cutoff (marker present, not started after the slot freed)"; fi
rm -f "$T/no_start_after"
check "the held waiting trial goes on once the cutoff is removed" 1 1 "o1 w1"

[ "$fails" -eq 0 ] && echo "all passed" || { echo "$fails failed"; exit 1; }
