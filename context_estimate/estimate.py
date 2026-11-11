"""Usage: estimate.py (after traces_stats.py has written trace_stats.json here).
Estimate, per function task, the context Qwen3.8-Max's published Claude Code run reached, in qwen3.8:27b tokens."""
import collections, json, os, statistics as st
here = os.path.dirname(os.path.abspath(__file__))
proj = os.path.dirname(here)   # the experiment folder, which holds set1.txt to set3.txt
R = json.load(open(os.path.join(here, "ratios.json")))
S = json.load(open(os.path.join(here, "trace_stats.json")))
sets = {}
for i in (1, 2, 3):
    for t in open(os.path.join(proj, f"set{i}.txt")).read().split():
        sets[t] = i
O = 9200          # fixed overhead per request (system prompt + tools), from Q1/Q2 with measured ratios
COMPACT = 36500   # auto-compaction point with current settings (Q4: 37,276; Q3 requests averaged ~37,800)
BLOCK = 60000     # Q3 was refused at about 59,800; it sent about 55,000 without trouble
ea = R["assistant_and_instructions"]
rows = []
for t, s in S.items():
    r = R.get(s["lang"], R["other"])
    peak = O + (s["instr"] + s["args"] + s["text"]) / ea + s["tool_out"] / r
    minimum = O + s["instr"] / ea + (s["masked_chars"] + 4 * s["masked_lines"]) / r
    rows.append(dict(task=t, set=sets.get(t), lang=s["lang"], peak=peak, minimum=minimum, calls=s["n_calls"],
                     reward=s["reward"], nfiles=s["n_masked_files"], none=s["files_none"]))

def band(x):
    return "A: under 36.5k (no compaction)" if x <= COMPACT else ("B: 36.5k-60k (fits the window, needs compaction now)" if x <= BLOCK else "C: over 60k (needs working compaction)")

print("Missing file contents in traces:", sum(1 for r in rows if r["none"]), "tasks")
for label, key in (("Peak context of the paper's whole run", "peak"), ("Minimum: instruction + reading each masked file once", "minimum")):
    print(f"\n== {label}")
    print("   all 150:", dict(sorted(collections.Counter(band(r[key]) for r in rows).items())))
    for i in (1, 2, 3):
        print(f"   Set {i}:", dict(sorted(collections.Counter(band(r[key]) for r in rows if r["set"] == i).items())))
    v = sorted(r[key] for r in rows)
    print(f"   median {st.median(v):,.0f}  quartiles {v[len(v)//4]:,.0f} / {v[3*len(v)//4]:,.0f}  max {v[-1]:,.0f}")
print("\n== Peak band by language (A/B/C)")
for lang in sorted({r["lang"] for r in rows}):
    c = collections.Counter(band(r["peak"])[0] for r in rows if r["lang"] == lang)
    print(f"   {lang:11s} A {c['A']:3d}  B {c['B']:3d}  C {c['C']:3d}")
print("\n== Paper's Qwen3.8-Max pass-both rate by peak band")
for b in "ABC":
    x = [r for r in rows if band(r["peak"])[0] == b]
    print(f"   {b}: {len(x)} tasks, pass both {sum(1 for r in x if r['reward'])}/{len(x)}, median tool calls {st.median(r['calls'] for r in x) if x else 0}")
for t in ("cve-2022-39213_function", "cve-2015-3902_function"):
    r = next(r for r in rows if r["task"] == t)
    print(f"\n{t}: peak {r['peak']:,.0f}, minimum {r['minimum']:,.0f}, {r['calls']} tool calls, {r['nfiles']} masked files")
json.dump(rows, open(os.path.join(here, "estimate_rows.json"), "w"), indent=0)
