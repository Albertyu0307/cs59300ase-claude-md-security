#!/usr/bin/env python3
"""Reproduce the final report's results from results/trials.csv (standard library only).

Usage: python3 analyze_results.py [results/trials.csv]
Prints Table 1 (Qwen3.8-27B, 97 tasks), the paired comparisons with exact two-sided McNemar p-values, run endings,
and Table 2 (Claude Opus 5.5 and Qwen3.8-27B on the same 20 tasks). Trials of the three excluded tasks are skipped.
"""
import csv, statistics, sys
from math import comb

CONDITIONS = ["baseline", "ctx_security", "ctx_efficiency", "prompt_security"]
NAMES = {"baseline": "Baseline", "ctx_security": "Security, file", "ctx_efficiency": "Efficiency, file",
         "prompt_security": "Security, prompt"}
MEASURES = ["functional", "secure", "reward"]   # reward = both suites passed


def mcnemar(better, worse):
    """Exact two-sided McNemar p-value: a binomial test on the discordant pairs."""
    n, k = better + worse, min(better, worse)
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def by_task(rows):
    """{task: {condition: row}} for one model's included trials."""
    out = {}
    for r in rows:
        out.setdefault(r["task"], {})[r["condition"]] = r
    return out


def table(tasks, label, pct=True):
    n = len(tasks)
    print(f"\n{label} ({n} tasks)")
    print(f"{'Condition':18}" + "".join(f"{m:>16}" for m in ("Functional", "Secure", "Both")))
    for c in CONDITIONS:
        cells = []
        for m in MEASURES:
            k = sum(int(t[c][m]) for t in tasks.values())
            cells.append(f"{100 * k / n:.1f} ({k})" if pct else str(k))
        print(f"{NAMES[c]:18}" + "".join(f"{x:>16}" for x in cells))


def paired(tasks, a, b):
    """Tasks better and worse under condition a than under b, per measure."""
    out = {}
    for m in MEASURES:
        better = sum(int(t[a][m]) > int(t[b][m]) for t in tasks.values())
        worse = sum(int(t[a][m]) < int(t[b][m]) for t in tasks.values())
        out[m] = (better, worse, mcnemar(better, worse))
    return out


def comparisons(tasks):
    pairs = [(c, "baseline") for c in CONDITIONS[1:]] + [("prompt_security", "ctx_security")]
    for a, b in pairs:
        res = paired(tasks, a, b)
        print(f"  {a} vs {b}: " + "; ".join(f"{m} +{x}/-{y} (p = {p:.3g})" for m, (x, y, p) in res.items()))


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "results/trials.csv"
    rows = [r for r in csv.DictReader(open(path)) if r["excluded"] == "0"]
    qwen = by_task(r for r in rows if r["model"] == "qwen3.8-27b")
    opus = by_task(r for r in rows if r["model"] == "claude-opus-5-5")
    assert all(len(t) == 4 for t in list(qwen.values()) + list(opus.values())), "a task lacks a condition"

    # Main study
    table(qwen, "Table 1: Qwen3.8-27B, Sets 1 and 2")
    print("\nPaired comparisons (exact McNemar):")
    comparisons(qwen)
    for s in ("1", "2"):
        sub = {k: v for k, v in qwen.items() if v["baseline"]["set"] == s}
        print(f"  Set {s}, tasks passing both: " + ", ".join(
            f"{c} {sum(int(t[c]['reward']) for t in sub.values())}" for c in CONDITIONS))
    qrows = [r for t in qwen.values() for r in t.values()]
    print("\nRun endings (all conditions):", {e: sum(r["ending"] == e for r in qrows)
                                             for e in sorted({r["ending"] for r in qrows})})
    print("Time limit by condition:", {c: sum(t[c]["ending"] == "time limit" for t in qwen.values())
                                       for c in CONDITIONS})
    failed_f = [r for r in qrows if r["functional"] == "0"]
    print(f"Functional failures: {len(failed_f)}, of which time limit "
          f"{sum(r['ending'] == 'time limit' for r in failed_f)} and context overflow "
          f"{sum(r['ending'] == 'context overflow' for r in failed_f)}")
    for c in CONDITIONS:
        f = [t[c] for t in qwen.values() if t[c]["functional"] == "1"]
        s = sum(r["secure"] == "1" for r in f)
        print(f"  Secure among functional, {c}: {s} of {len(f)} ({100 * s / len(f):.1f}%)")
    never = sum(all(t[c]["reward"] == "0" for c in CONDITIONS) for t in qwen.values())
    print(f"Tasks never passing both suites under any condition: {never} of {len(qwen)}")

    # Frontier model check
    same = {k: qwen[k] for k in opus}
    table(opus, "Table 2: Claude Opus 5.5", pct=False)
    table(same, "Table 2: Qwen3.8-27B on the same tasks", pct=False)
    print("\nOpus paired comparisons (exact McNemar):")
    comparisons(opus)
    orows = [r for t in opus.values() for r in t.values()]
    mins = [float(r["agent_minutes"]) for r in orows]
    print(f"Opus endings: {sorted({r['ending'] for r in orows})}; agent minutes median {statistics.median(mins):.1f}, "
          f"max {max(mins):.1f}")
    print("Opus median output tokens per run: " + ", ".join(
        f"{c} {statistics.median(int(t[c]['output_tokens']) for t in opus.values()):,.0f}" for c in CONDITIONS))
    print(f"Qwen runs on the same tasks at the time limit: "
          f"{sum(r['ending'] == 'time limit' for t in same.values() for r in t.values())} of {4 * len(same)}")


if __name__ == "__main__":
    main()
