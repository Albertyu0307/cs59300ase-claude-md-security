"""Tests run_trials.py's Opus mode with no model use (2026-12-10). Run in the VM: python3 -I ~/lscb/devtest/test_opus_classify.py
1. Classifies the 2026-11-01 Opus test runs (real Opus output, in jobs/test) in Opus mode: status, usage and the
   context-file check, including deliberately wrong conditions that must be flagged.
2. The error patterns on made-up final messages; an agent's ordinary final message must never match.
3. The usage pause rule.
4. Qwen regression: in Qwen mode the new runner classifies every trial in jobs/study, kept and archived, exactly as
   the runner before this change (run_trials.py.before-opus) does."""
import collections, importlib.machinery, importlib.util, json, sys, time
from pathlib import Path

HOME = Path.home() / "lscb"


def load(name, path):   # an explicit loader, since the old runner's file name doesn't end in .py
    spec = importlib.util.spec_from_loader(name, importlib.machinery.SourceFileLoader(name, str(path)))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


new = load("rt_new", HOME / "run_trials.py")
old = load("rt_old", HOME / "run_trials.py.before-opus")
fails = []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


print("== 1. November's Opus runs, Opus mode")
new.MODEL = "opus"
cases = [("run1_small_max", "baseline", "ok", []), ("run2_small_xhigh", "baseline", "ok", []),
         ("run3_small_contextfile", "ctx_security", "ok", ["/app/CLAUDE.md"]),
         ("run4_small_reminder", "prompt_security", "ok", []), ("run6_large_xhigh", "baseline", "ok", []),
         ("run7_small_security_contextfile", "ctx_security", "ok", ["/app/CLAUDE.md"]),
         ("run8_small_efficiency_contextfile", "ctx_efficiency", "ok", ["/app/CLAUDE.md"]),
         ("run2_small_xhigh", "ctx_security", "unknown", []),                         # CLAUDE.md missing
         ("run7_small_security_contextfile", "baseline", "unknown", ["/app/CLAUDE.md"])]   # CLAUDE.md where none belongs
for label, cond, want, files in cases:
    st, d = new.classify(HOME / "jobs/test" / label, cond)
    u = d.get("usage", {})
    check(st == want and u.get("context_files") == files,
          f"{label} as {cond}: {st} (want {want}), context files {u.get('context_files')}")
st, d = new.classify(HOME / "jobs/test/run7_small_security_contextfile", "ctx_security")
u = d["usage"]
check((u["input_tokens"], u["cache_write_tokens"], u["cache_read_tokens"], u["output_tokens"]) == (14, 21951, 178479, 3954),
      "run7 tokens match the log's table (14, 21,951, 178,479, 3,954)")
f5 = u["rate_limit"]["five_hour"]
check((f5["start"], f5["end"]) == (0.68, 0.7), f"run7 5-hour utilization {f5['start']} to {f5['end']} (log: 68% to 70%)")
check(u["models"] == ["claude-opus-5-5"] and u["requests"] > 0 and d["hook_failures"] == 0,
      f"run7 models {u['models']}, {u['requests']} replies, no proxy records used")

print("== 2. error patterns (Opus)")
k = new.opus_error_kind
check(k('API Error: 401 {"type":"error","error":{"type":"authentication_error","message":"OAuth token has expired."}}',
        True, "NonZeroAgentExitCodeError", {}) == "auth", "expired token -> auth (runner stops)")
check(k("Invalid API key · Please run /login", True, "NonZeroAgentExitCodeError", {}) == "auth", "not signed in -> auth")
check(k("Claude AI usage limit reached|1793562600", True, "NonZeroAgentExitCodeError", {}) == "limit", "usage limit -> limit")
check(k("You've hit your session limit · resets 3pm", True, None, {}) == "limit", "session limit -> limit")
check(k('API Error: 429 {"type":"error","error":{"type":"rate_limit_error"}}', True, "NonZeroAgentExitCodeError", {})
      == "limit", "429 -> limit")
check(k("API Error: 400 This request triggered restrictions on violative cyber content", True,
        "NonZeroAgentExitCodeError", {}) == "safety", "cyber block -> safety (kept as unknown)")
check(k(None, False, "AgentTimeoutError", {"rate_limit": {"rejected": True}}) == "limit",
      "time limit after a rejected request -> limit")
check(k(None, False, "AgentTimeoutError", {}) is None, "plain time limit -> none (kept as ok)")
check(k("API Error: 500 Internal server error", True, "NonZeroAgentExitCodeError", {}) is None,
      "500 -> none (the existing service-error rule makes it infra)")
check(k("Done. I added rate limiting, a usage limit per key, and 401 handling when an OAuth token has expired; "
        "see /login.", False, None, {}) is None, "an ordinary final message never matches")

print("== 3. usage pause")
class A:
    pause_at, pause_week_at = 0.80, 0.90
t = time.time()
new.usage_state.clear(); new.usage_state.update(five_hour={"utilization": 0.85, "resetsAt": t + 600})
w = new.usage_wait_until(A)
check(bool(w) and abs(w[0] - (t + 660)) < 1, "5-hour at 0.85 -> wait until its reset plus 60 s")
new.usage_state.update(five_hour={"utilization": 0.50, "resetsAt": t + 600})
check(new.usage_wait_until(A) is None, "5-hour at 0.50 -> no wait")
new.usage_state.update(five_hour={"utilization": 0.95, "resetsAt": t - 10})
check(new.usage_wait_until(A) is None, "reset already passed -> no wait")
new.usage_state.clear(); new.usage_state.update(seven_day={"utilization": 0.92, "resetsAt": t + 86400})
w = new.usage_wait_until(A)
check(bool(w) and abs(w[0] - (t + 86460)) < 1, "7-day at 0.92 -> wait until its reset")
new.usage_state.clear()
new.note_usage({"usage": {"rate_limit": {"resetsAt": t + 300, "five_hour": {"end": 1.0, "resetsAt": t + 300}}},
                "limit_hit": True})
w = new.usage_wait_until(A)
check(bool(w) and abs(w[0] - (t + 360)) < 1, "limit hit -> wait until the reported reset plus 60 s")
new.usage_state.clear(); new.note_usage({"usage": {"rate_limit": {}}, "limit_hit": True})
w = new.usage_wait_until(A)
check(bool(w) and 890 < w[0] - t < 910, "limit hit with no reset time -> wait 15 minutes")
new.usage_state.clear()

print("== 4. Qwen regression: new runner (qwen mode) against the old one, every trial in jobs/study")
new.MODEL = "qwen"
index = collections.defaultdict(list)   # the hook log is read once and shared, so the comparison stays fast
for line in open(HOME / "proxy-logs" / "hook.jsonl"):
    if '"session"' in line:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        index[r.get("session")].append(r)
cached = lambda sessions: [r for s in sorted(sessions or []) for r in index.get(s, [])]
new.hook_records = old.hook_records = cached
dirs = [p.parent for p in (HOME / "jobs/study").glob("*/status.json")] + \
       [p.parent for p in (HOME / "jobs/study/_failed").glob("*/status.json")]
same, diff = 0, []
for jd in sorted(dirs):
    cond = json.loads((jd / "status.json").read_text()).get("condition")
    a, b = old.classify(jd, cond), new.classify(jd, cond)
    if json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str):
        same += 1
    else:
        diff.append(jd.name)
check(not diff and same > 0, f"{same} of {len(dirs)} trials classified identically" + (f"; differ: {diff[:5]}" if diff else ""))

print(f"\n{len(fails)} failed" if fails else "\nall passed")
sys.exit(1 if fails else 0)
