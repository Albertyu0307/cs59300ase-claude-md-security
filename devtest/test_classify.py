"""Unit test for run_trials.classify's usage totals and context-file check, on synthetic trials (no Docker, no Purdue).
Usage: python3 -I test_classify.py <folder holding run_trials.py>"""
import json, sys, tempfile
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import run_trials as rt

tmp = Path(tempfile.mkdtemp())
rt.HOME = tmp
(tmp / "proxy-logs").mkdir()
hook = tmp / "proxy-logs" / "hook.jsonl"
cases = [  # (condition, context files the hook saw, final message, expected status)
    ("baseline", [], "Done.", "ok"),
    ("baseline", ["/app/CLAUDE.md"], "Done.", "unknown"),
    ("prompt_security", ["/app/AGENTS.md"], "Done.", "unknown"),
    ("ctx_security", ["/app/CLAUDE.md"], "Done.", "ok"),
    ("ctx_efficiency", [], "Done.", "unknown"),
    ("baseline", [], "Autocompact is thrashing: the context refilled to the limit within 3 turns", "ok"),
]
lines = []
for i, (cond, files, final, _) in enumerate(cases):
    sid = f"00000000-0000-0000-0000-{i:012d}"
    job = tmp / f"job{i}"
    trial = job / "2026-11-11__00-00-00" / "task__x"
    (trial / "agent" / "sessions" / "projects" / "-app").mkdir(parents=True)
    (trial / "agent" / "sessions" / "projects" / "-app" / f"{sid}.jsonl").write_text("{}\n")
    exc = {"exception_type": "NonZeroAgentExitCodeError"} if "thrashing" in final else None
    (trial / "result.json").write_text(json.dumps({
        "exception_info": exc, "verifier_result": {"rewards": {"reward": 0, "functional": 0, "secure": 0}},
        "agent_execution": {"started_at": "2026-11-11T00:00:00Z", "finished_at": "2026-11-11T00:10:00Z"}}))
    (trial / "agent" / "claude-code.txt").write_text(json.dumps({"type": "result", "result": final}) + "\n")
    for k in range(2):
        lines.append({"event": "request", "session": sid, "memory_files": files, "t": "2026-11-11T00:01:00+0000"})
        lines.append({"event": "success", "session": sid, "summary": k == 1, "finish_reason": "stop",
                      "usage": {"prompt_tokens": 1000, "completion_tokens": 300, "reasoning_tokens": 200},
                      "t": "2026-11-11T00:02:00+0000"})
lines.append({"event": "success", "session": "someone-else", "usage": {"prompt_tokens": 99999}, "t": "2026-11-11T00:02:00+0000"})
hook.write_text("\n".join(json.dumps(x) for x in lines) + "\n")

bad = 0
for i, (cond, files, final, want) in enumerate(cases):
    status, d = rt.classify(tmp / f"job{i}", cond)
    u = d["usage"]
    ok_usage = (u["requests"], u["prompt_tokens"], u["reasoning_tokens"], u["summaries"]) == (2, 2000, 400, 1)
    flag = "PASS" if status == want and ok_usage else "FAIL"
    bad += flag == "FAIL"
    print(f"{flag} {cond:15} files={files} -> {status:7} (want {want}) usage ok={ok_usage} | {d.get('why')}")
print("all passed" if not bad else f"{bad} failed")
