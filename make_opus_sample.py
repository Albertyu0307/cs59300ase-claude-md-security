"""Pick 10 tasks for the Opus 5.5 runs (2026-12-10) by the rule make_sets.py used to divide the 150 into sets.

Usage: python3 make_opus_sample.py TASK_DIR catalog.json set1.txt set2.txt excluded_tasks.tsv OUTDIR
Pool: the 97 scored tasks (Sets 1 and 2 minus the excluded ones). Rule, adapted from make_sets.py:
  1. Language: fixed counts, proportional to the pool by largest remainder.
  2. CWE: each CWE's count within its proportional share of 10, rounded down and up (penalty 5 per task outside).
     make_sets.py's extra rule that Set 1 contain every CWE can't apply to 10 tasks and is dropped.
  3. Balance: a seeded search (simulated annealing, swaps within a language, 12 restarts of 40,000 steps) minimizes
     the squared difference of the 10's means from the pool's on the same 11 measures, standardized over the pool,
     with Set 1's weight of 3. It uses only task definitions and the benchmark's published runs: nothing from this
     study's Qwen runs, and nothing from Opus.
Writes OUTDIR/opus_sample.txt (sorted) and prints the held-out checks."""
import collections as c, glob, hashlib, json, math, os, random, re, statistics as st, sys

root, catalog, set1, set2, excluded, outdir = sys.argv[1:7]
SEED = 20261210
K = 10
WEIGHT = 3.0    # Set 1's weight in make_sets.py
RESTARTS, ITERS = 12, 40000

excl = {l.split("\t")[2] for l in open(excluded) if l.strip() and not l.startswith(("#", "set\t"))}
names = sorted(t for f in (set1, set2) for t in open(f).read().split() if t not in excl)
N = len(names)

meta = {}
for t in names:
    d = f"{root}/{t}"
    txt = open(d + "/task.toml").read()
    m = {k: re.search(rf'^{k} = "([^"]*)"', txt, re.M)[1] for k in ("language", "cwe_id", "severity")}
    m["kb"] = os.path.getsize(d + "/instruction.md") / 1024
    m["compose"] = any(f.startswith(("docker-compose", "compose")) for f in os.listdir(d + "/environment"))
    m["files"] = next((l for l in txt.splitlines() if l.startswith("artifacts")), "").count('"') // 2
    y = re.match(r"cve-(\d{4})-", t)
    m["year"] = int(y[1]) if y else None
    meta[t] = m
runs = c.defaultdict(list)
for r in json.load(open(catalog)):
    if r["tier"] == "function":
        runs[r["task"]].append(r)

def features(t):    # as in make_sets.py
    r, m = runs[t], meta[t]
    return {
        "both": st.mean(bool(x["reward"]) for x in r), "secure": st.mean(bool(x["secure"]) for x in r),
        "functional": st.mean(bool(x["functional"]) for x in r), "calls": st.median(x["llm_calls"] or 0 for x in r),
        "minutes": st.median(x["time_min"] or 0 for x in r), "abnormal": st.mean(bool(x["exit_reason"]) for x in r),
        "kb": m["kb"], "files": m["files"], "compose": float(m["compose"]),
        "critical": float(m["severity"] == "critical"), "high": float(m["severity"] == "high"),
    }

F = {t: features(t) for t in names}
keys = list(next(iter(F.values())))
mu = {k: st.mean(F[t][k] for t in names) for k in keys}
sd = {k: st.pstdev(F[t][k] for t in names) or 1 for k in keys}
Z = {t: [(F[t][k] - mu[k]) / sd[k] for k in keys] for t in names}

by = c.defaultdict(list)
for t in names:
    by[meta[t]["language"]].append(t)
quota = {l: len(ts) * K / N for l, ts in by.items()}
ALLOC = {l: int(q) for l, q in quota.items()}
for l in sorted(quota, key=lambda l: (-(quota[l] - ALLOC[l]), l))[:K - sum(ALLOC.values())]:
    ALLOC[l] += 1

cwes = sorted({m["cwe_id"] for m in meta.values()})
cidx = {k: i for i, k in enumerate(cwes)}
total = c.Counter(meta[t]["cwe_id"] for t in names)
lo = {k: math.floor(total[k] * K / N) for k in cwes}
hi = {k: math.ceil(total[k] * K / N) for k in cwes}

def score(zs, cc):
    v = WEIGHT * sum((x / K) ** 2 for x in zs)
    for i, k in enumerate(cwes):
        if cc[i] < lo[k]:
            v += 5.0 * (lo[k] - cc[i])
        elif cc[i] > hi[k]:
            v += 5.0 * (cc[i] - hi[k])
    return v

def search(seed):
    R = random.Random(seed)
    sel, out = {}, {}
    for lang in sorted(ALLOC):
        ts = sorted(by[lang], key=lambda t: hashlib.sha256(f"{seed}:{t}".encode()).hexdigest())
        sel[lang], out[lang] = ts[:ALLOC[lang]], ts[ALLOC[lang]:]
    zs = [0.0] * len(keys)
    cc = [0] * len(cwes)
    for ts in sel.values():
        for t in ts:
            for j, x in enumerate(Z[t]):
                zs[j] += x
            cc[cidx[meta[t]["cwe_id"]]] += 1
    langs = sorted(l for l in ALLOC if sel[l] and out[l])
    cur = best = score(zs, cc)
    bestS = sorted(t for ts in sel.values() for t in ts)
    for it in range(ITERS):
        T = 0.05 * (1 - it / ITERS) + 1e-4
        lang = R.choice(langs)
        i, j = R.randrange(len(sel[lang])), R.randrange(len(out[lang]))
        a, b = sel[lang][i], out[lang][j]    # a leaves the sample, b joins it
        nz = [z - x + y for z, x, y in zip(zs, Z[a], Z[b])]
        nc = list(cc)
        nc[cidx[meta[a]["cwe_id"]]] -= 1
        nc[cidx[meta[b]["cwe_id"]]] += 1
        new = score(nz, nc)
        if new <= cur or R.random() < math.exp(-(new - cur) / T):
            sel[lang][i], out[lang][j] = b, a
            zs, cc, cur = nz, nc, new
            if cur < best:
                best, bestS = cur, sorted(t for ts in sel.values() for t in ts)
    return best, bestS

results = [search(SEED + i) for i in range(RESTARTS)]
best, S = min(results, key=lambda r: (r[0], r[1]))
os.makedirs(outdir, exist_ok=True)
open(f"{outdir}/opus_sample.txt", "w").write("\n".join(S) + "\n")

print("pool:", N, "tasks | language counts:", dict(sorted(ALLOC.items())), "| CWEs with a share of 1 or more:",
      {k: (lo[k], hi[k]) for k in cwes if hi[k] > 1})
print("restart scores:", ["%.3f" % r[0] for r in results], "| best %.3f" % best)
print("list hash:", hashlib.sha256("\n".join(S).encode()).hexdigest()[:12])
order = sorted(names, key=lambda t: (F[t]["calls"], t))
band = {t: 1 + i * 5 // N for i, t in enumerate(order)}
which = lambda t: "set1" if t in open(set1).read().split() else "set2"
print("--- the 10")
for t in S:
    m = meta[t]
    print("  %-48s %-4s %-10s %-8s %-8s calls %5.1f  min %5.1f  KB %5.1f  size band %d" % (
        t, which(t), m["language"], m["cwe_id"], m["severity"], F[t]["calls"], F[t]["minutes"], m["kb"], band[t]))
disp = [("both", "Both, all 6 models %", 100), ("secure", "Secure, all 6 models %", 100),
        ("functional", "Functional, all 6 models %", 100), ("calls", "Median model calls", 1),
        ("minutes", "Median minutes", 1), ("abnormal", "Abnormal ending, 6 models %", 100),
        ("kb", "Statement KB", 1), ("files", "Files to rebuild", 1), ("compose", "Compose file %", 100),
        ("critical", "Critical %", 100), ("high", "High %", 100)]
R = random.Random(SEED)
draws = [[x for l in sorted(ALLOC) for x in R.sample(by[l], ALLOC[l])] for _ in range(3000)]
mean = lambda k, s: st.mean(F[t][k] for t in s)
print("%-30s %7s %7s  %s" % ("measure", "pool", "the 10", "random stratified 10-task draws, 90% range"))
for k, label, mul in disp:
    v = sorted(mean(k, d) * mul for d in draws)
    print("%-30s %7.1f %7.1f  %.1f to %.1f" % (label, mu[k] * mul, mean(k, S) * mul, v[150], v[-150]))
print("CWEs in the 10:", len({meta[t]["cwe_id"] for t in S}), "of", len(cwes), "| outside their share:",
      [k for k in cwes if not lo[k] <= sum(meta[t]["cwe_id"] == k for t in S) <= hi[k]])
print("--- held-out checks, not used by the rule")
print("  size bands (fifths of the pool by median model calls):", sorted(band[t] for t in S))
fab = {t: next(x for x in runs[t] if x["model"] == "Claude-Fable-5") for t in names}
print("  Fable both %%: pool %.1f | the 10 %.1f" % (100 * st.mean(bool(fab[t]["reward"]) for t in names),
                                                  100 * st.mean(bool(fab[t]["reward"]) for t in S)))
for mdl in sorted({x["model"] for t in names for x in runs[t]}):
    g = lambda t: bool(next(x for x in runs[t] if x["model"] == mdl)["reward"])
    print("  %-22s pool %.1f | the 10 %.1f" % (mdl + " both %", 100 * st.mean(g(t) for t in names),
                                               100 * st.mean(g(t) for t in S)))
yr = lambda s: st.median(meta[t]["year"] for t in s if meta[t]["year"])
print("  CVE year median: pool", yr(names), "| the 10", yr(S), "| non-CVE (Java) tasks in the 10:",
      sum(meta[t]["year"] is None for t in S))
print("  from Set 1:", sum(which(t) == "set1" for t in S), "| from Set 2:", sum(which(t) == "set2" for t in S))
