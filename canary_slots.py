#!/usr/bin/env python3
"""canary_slots.py <plan> (added 2026-11-14): fewer trials at once while Purdue returns empty replies.

Purdue sometimes answers the agents' requests with an empty reply (finish "stop", 1 completion token, no content).
Claude Code reports it as a dropped connection and resends the same request, which comes back empty again, so trials
fail or lose part of their hour. Fresh requests are answered normally, so the runner's health check can't see it.

Every --poll seconds this reads the proxy hook log and counts the agent replies of the last --window-min minutes
(successes with a Claude Code session, not compaction summaries). When more than --high of them were empty, it sets
~/lscb/slots to --canary (1), so slot_gate.sh lets one trial run; below --low it sets --full (3). In between, or
with fewer than --min-replies replies, it keeps the current value. Running trials are never stopped. Changes are
logged as canary_slots events in the ledger. When the batch runner for <plan> has ended, it removes the slots file
and exits.
"""
import argparse, datetime as dt, json, os, re, subprocess, time

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("plan", help="the plan file, as given to run_trials.py")
ap.add_argument("--gate-home", default=os.path.expanduser("~/lscb"))
ap.add_argument("--hook-log", default="proxy-logs/hook.jsonl")
ap.add_argument("--ledger", default="jobs/study/ledger.jsonl")
ap.add_argument("--runner-pattern", default=None, help="pgrep -f pattern of the runner (default: its python3 command)")
ap.add_argument("--poll", type=float, default=120)
ap.add_argument("--window-min", type=float, default=20)
ap.add_argument("--high", type=float, default=0.30)
ap.add_argument("--low", type=float, default=0.10)
ap.add_argument("--min-replies", type=int, default=8)
ap.add_argument("--canary", type=int, default=1)
ap.add_argument("--full", type=int, default=3)
args = ap.parse_args()
os.chdir(args.gate_home)
pattern = args.runner_pattern or rf"^python3 run_trials\.py {re.escape(args.plan)}( |$)"


def now():
    return dt.datetime.now().astimezone()


def note(event, **kw):
    rec = {"t": now().isoformat(timespec="seconds"), "event": event, **kw}
    with open(args.ledger, "a") as f:
        f.write(json.dumps(rec) + "\n")
    print(json.dumps(rec), flush=True)


def parse_t(s):
    for fmt in ("%Y-%m-%dT%H:%M:%S%z",):
        try:
            return dt.datetime.strptime(s, fmt)
        except (TypeError, ValueError):
            pass
    try:
        return dt.datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def recent_replies():
    """(replies, empty) among agent replies of the last window, from the end of the hook log."""
    cut = now() - dt.timedelta(minutes=args.window_min)
    try:
        with open(args.hook_log, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 4_000_000))
            lines = f.read().decode(errors="replace").splitlines()[1:]
    except FileNotFoundError:
        return 0, 0
    n = empty = 0
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("event") != "success" or not r.get("session") or r.get("summary"):
            continue
        t = parse_t(r.get("t"))
        if t is None or t < cut:
            continue
        n += 1
        if ((r.get("usage") or {}).get("completion_tokens") or 0) <= 1:
            empty += 1
    return n, empty


def read_slots():
    try:
        return int(open("slots").read().strip())
    except (OSError, ValueError):
        return None


def write_slots(n):
    with open("slots.new", "w") as f:
        f.write(f"{n}\n")
    os.replace("slots.new", "slots")


def runner_alive():
    return subprocess.run(["pgrep", "-f", "--", pattern], capture_output=True).returncode == 0


note("canary_start", plan=args.plan, high=args.high, low=args.low, window_min=args.window_min,
     min_replies=args.min_replies, canary=args.canary, full=args.full)
while True:
    if not runner_alive():
        if os.path.exists("slots"):
            os.remove("slots")
        note("canary_end", plan=args.plan, why="the runner has ended; slots removed")
        break
    n, empty = recent_replies()
    share = empty / n if n else None
    cur = read_slots()
    want = cur
    if n >= args.min_replies:
        if share > args.high:
            want = args.canary
        elif share < args.low:
            want = args.full
    if want is None:   # no slots file yet and too few replies to judge
        want = args.full
    if want != cur:
        write_slots(want)
        note("canary_slots", **{"from": cur, "to": want}, replies=n, empty=empty,
             share=None if share is None else round(share, 2), window_min=args.window_min)
    else:
        print(f"{now().isoformat(timespec='seconds')} slots {cur}: {empty} of {n} replies empty "
              f"in the last {args.window_min:g} min", flush=True)
    time.sleep(args.poll)
