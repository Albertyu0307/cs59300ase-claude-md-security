#!/usr/bin/env bash
# Tests canary_slots.py with a synthetic hook log and a fake runner in a scratch folder, so nothing live is touched.
# Usage: test_canary_slots.sh <path to canary_slots.py>
canary="$(realpath "$1")"
T=$(mktemp -d); trap 'pkill -9 -f "$T/" 2>/dev/null; rm -rf "$T"' EXIT
mkdir -p "$T/proxy-logs" "$T/jobs"; touch "$T/jobs/ledger.jsonl" "$T/proxy-logs/hook.jsonl"
fails=0

replies() {   # count empty|good minutes_ago [summary|nosession]: append synthetic hook successes
  python3 - "$@" >> "$T/proxy-logs/hook.jsonl" <<'EOF'
import json, sys, datetime as dt
n, kind, ago = int(sys.argv[1]), sys.argv[2], float(sys.argv[3])
extra = sys.argv[4] if len(sys.argv) > 4 else ""
t = (dt.datetime.now().astimezone() - dt.timedelta(minutes=ago)).strftime("%Y-%m-%dT%H:%M:%S%z")
for i in range(n):
    r = {"event": "success", "t": t, "session": None if extra == "nosession" else f"s{i % 3}", "summary": extra == "summary",
         "finish_reason": "stop" if kind == "empty" else "tool_calls",
         "usage": {"prompt_tokens": 9000, "completion_tokens": 1 if kind == "empty" else 120}}
    print(json.dumps(r))
EOF
}
slots() { cat "$T/slots" 2>/dev/null || echo none; }
expect() {   # name want got
  if [ "$2" = "$3" ]; then echo "PASS $1 ($3)"; else echo "FAIL $1: want $2, got $3"; fails=$((fails+1)); fi
}

( exec -a "fakerunner plan.tsv" sleep 120 ) & runner=$!
# Old empty replies (outside the window), 3 recent empty ones (too few to judge): it starts at the full 3.
replies 50 empty 30; replies 3 empty 1
python3 "$canary" plan.tsv --gate-home "$T" --ledger jobs/ledger.jsonl --runner-pattern "fakerunner plan\.tsv" --poll 0.5 --window-min 20 \
  --min-replies 8 > "$T/canary.out" 2>&1 & cpid=$!
sleep 2;   expect "too few recent replies: full" 3 "$(slots)"
replies 7 empty 0.5; sleep 1.5
expect "10 of 10 recent replies empty: canary" 1 "$(slots)"
replies 60 good 0.5; sleep 1.5
expect "10 of 70 empty (14%), between the thresholds: stays at canary" 1 "$(slots)"
replies 40 good 0.5; replies 30 empty 0.5 summary; replies 30 empty 0.5 nosession; sleep 1.5
expect "10 of 110 empty (9%); summaries and session-less replies ignored: full" 3 "$(slots)"
replies 60 empty 0.5; sleep 1.5
expect "70 of 170 empty (41%): canary again" 1 "$(slots)"
kill "$runner"; wait "$runner" 2>/dev/null; sleep 1.5
expect "runner ended: slots removed" none "$(slots)"
expect "runner ended: canary exited" gone "$(kill -0 "$cpid" 2>/dev/null && echo running || echo gone)"
expect "ledger: start, 4 changes, end" "canary_start canary_slots canary_slots canary_slots canary_slots canary_end" \
  "$(python3 -c 'import json,sys; print(" ".join(json.loads(l)["event"] for l in open(sys.argv[1])))' "$T/jobs/ledger.jsonl")"

[ "$fails" -eq 0 ] && echo "all passed" || { echo "$fails failed"; cat "$T/canary.out"; exit 1; }
