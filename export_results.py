#!/usr/bin/env python3
"""Export one row per analysed trial to a CSV file, for the repo and the report's analyses.

Usage (in the VM, from ~/lscb): python3 export_results.py EXCLUDED_TASKS.tsv OUT.csv
Reads the kept trials (not the archived reruns in _failed/) of jobs/study (Qwen3.8-27B, Sets 1 and 2) and jobs/opus
(Claude Opus 5.5, Set 1 parts 1a and 1b). Reads only status.json and Harbor's result.json; prints no secrets.

Columns:
  model          qwen3.8-27b or claude-opus-5-5
  set, task_no   the task's set and its line number in set1.txt or set2.txt
  part           for Opus, the part of Set 1 (1a or 1b); empty for Qwen
  task           the benchmark task
  condition      baseline, ctx_security, ctx_efficiency (the sentence in CLAUDE.md) or prompt_security
  effort         reasoning effort
  label          the trial's label in the jobs folder
  attempt        which attempt was kept; earlier attempts were infrastructure failures, archived and rerun
  status         ok, or unknown (only the excluded tasks' trials)
  excluded       1 for the three tasks in excluded_tasks.tsv, which every analysis skips
  functional, secure, reward
                 the benchmark's verdicts (1 = pass); reward is 1 when both suites pass
  exception      Harbor's exception type, empty when the agent finished normally
  ending         finished, time limit, context overflow, or the runner's reason for an unknown trial
  agent_minutes  the agent's working time, from Harbor's agent_execution timestamps
  output_tokens  model output tokens, including reasoning (Qwen: from the proxy log; Opus: Claude Code's result)
  requests       model requests
"""
import csv, datetime as dt, json, re, sys
from pathlib import Path

HOME = Path.home() / "lscb"
FIELDS = ["model", "set", "task_no", "part", "task", "condition", "effort", "label", "attempt", "status", "excluded",
          "functional", "secure", "reward", "exception", "ending", "agent_minutes", "output_tokens", "requests"]


def minutes(job_dir, trial):
    r = json.loads((job_dir / trial / "result.json").read_text())
    ae = r.get("agent_execution") or {}
    if not ae.get("started_at") or not ae.get("finished_at"):
        return ""
    t0, t1 = (dt.datetime.fromisoformat(ae[k].replace("Z", "+00:00")) for k in ("started_at", "finished_at"))
    return f"{(t1 - t0).total_seconds() / 60:.2f}"


def ending(s):
    if s.get("status") != "ok":
        return s.get("why") or s.get("status")
    exc, why = s.get("exception"), s.get("why") or ""
    if exc is None:
        return "finished"
    if exc == "AgentTimeoutError":
        return "time limit"
    if "context overflow" in why or "thrashing" in why:   # a review note can replace the runner's reason
        return "context overflow"
    return exc


def rows(root, model, set_of):
    for p in sorted(root.glob("*/status.json")):
        s = json.loads(p.read_text())
        rw, u = s.get("rewards") or {}, s.get("usage") or {}
        m = re.match(r"s(\d)-(\d\d)-", s["label"])
        st, no = (m.group(1), str(int(m.group(2)))) if m else set_of.get(s["task"], ("", ""))
        part = re.match(r"o(1[a-e])-", s["label"])
        yield {"model": model, "set": st, "task_no": no, "part": part.group(1) if part else "", "task": s["task"],
               "condition": s["condition"], "effort": s["effort"], "label": s["label"], "attempt": s["attempt"],
               "status": s["status"], "excluded": "", "functional": rw.get("functional", ""),
               "secure": rw.get("secure", ""), "reward": rw.get("reward", ""), "exception": s.get("exception") or "",
               "ending": ending(s), "agent_minutes": minutes(p.parent, s["trial"]),
               "output_tokens": u.get("completion_tokens", u.get("output_tokens", "")),
               "requests": u.get("requests", "")}


def main():
    excluded_tsv, out = sys.argv[1:3]
    excluded = {(r["set"], r["task_no"]) for r in csv.DictReader(
        (l for l in open(excluded_tsv) if not l.startswith("#")), delimiter="\t")}
    qwen = list(rows(HOME / "jobs" / "study", "qwen3.8-27b", {}))
    set_of = {r["task"]: (r["set"], r["task_no"]) for r in qwen}
    opus = list(rows(HOME / "jobs" / "opus", "claude-opus-5-5", set_of))
    for r in qwen + opus:
        r["excluded"] = int((r["set"], r["task_no"]) in excluded)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(qwen + opus)
    print(f"{len(qwen)} Qwen and {len(opus)} Opus trials written to {out}")


if __name__ == "__main__":
    main()
