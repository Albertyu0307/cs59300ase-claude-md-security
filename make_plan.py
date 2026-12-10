"""Write a run_trials.py plan for one task set: every task under all four conditions.
Usage: python3 make_plan.py <set file> <effort> <label prefix> [qwen|opus] > plans/<name>.tsv
The model defaults to qwen, whose plans are unchanged. An opus plan (added 2026-12-10) carries a "# model: opus" line,
so that run_trials.py runs it only with --model opus, and allows Opus's effort levels.

Order: task by task, in the set file's order, so that each task's four conditions run close together in time and
changes on Purdue's side over a multi-day run fall on all conditions alike. The order of the four conditions rotates
from task to task, so that with parallel trials no condition always starts first or last."""
import sys

CONDITIONS = ["baseline", "ctx_security", "ctx_efficiency", "prompt_security"]

EFFORTS = {"qwen": ("low", "medium", "xhigh"), "opus": ("low", "medium", "high", "xhigh", "max")}

set_file, effort, prefix = sys.argv[1:4]
model = sys.argv[4] if len(sys.argv) > 4 else "qwen"
if model not in EFFORTS:
    raise SystemExit("model must be qwen or opus")
if effort not in EFFORTS[model]:
    raise SystemExit(f"effort for {model} must be one of {', '.join(EFFORTS[model])}")
tasks = open(set_file).read().split()
if model == "qwen":
    print(f"# {len(tasks)} tasks from {set_file} x {len(CONDITIONS)} conditions, effort {effort}. Made by make_plan.py.")
else:
    print(f"# {len(tasks)} tasks from {set_file} x {len(CONDITIONS)} conditions, effort {effort}, model {model}. "
          "Made by make_plan.py.")
    print(f"# model: {model}")
for i, task in enumerate(tasks):
    for k in range(len(CONDITIONS)):
        cond = CONDITIONS[(i + k) % len(CONDITIONS)]
        print(f"{prefix}-{i + 1:02d}-{task}-{cond}\t{task}\t{effort}\t{cond}")
