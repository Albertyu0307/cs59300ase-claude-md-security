"""Divide Set 1's 49 scored tasks into five parts of 10, 10, 10, 10 and 9 (2026-12-10), by make_sets.py's rule.

Usage: python3 make_set1_parts.py TASK_DIR catalog.json set1.txt excluded_tasks.tsv OUTDIR
Pool: Set 1 minus its excluded task (task 39). Rule, adapted from make_sets.py:
  1. Language: each language split across the parts as evenly as its count allows. The extra tasks go, language by
     language (most extras first, then by name), to the parts that still need the most (ties to the earlier part).
  2. CWE: each CWE's count in each part within the floor and ceiling of a fifth of its count (penalty 5 per task
     outside). make_sets.py's rule that the first set contain every CWE can't apply to 10 tasks and is dropped.
  3. Balance: a seeded search (swaps within a language, 12 restarts of 40,000 steps) minimizes each part's squared
     mean difference from the 49 on the same 11 measures, standardized over the 49. Part 1 counts three times as
     much as each other part. Uses only task definitions and the benchmark's published runs: nothing from this
     study's Qwen runs, and nothing from Opus.
Writes OUTDIR/set1a.txt to set1e.txt (each sorted) and prints the held-out checks."""
import collections as c, hashlib, json, math, os, random, re, statistics as st, sys

root, catalog, set1, excluded, outdir = sys.argv[1:6]
SEED = 20261210
SIZES = (10, 10, 10, 10, 9)
SET_WEIGHT = (3.0, 1.0, 1.0, 1.0, 1.0)
NAMES = ("set1a", "set1b", "set1c", "set1d", "set1e")
P = len(SIZES)
RESTARTS, ITERS = 12, 40000

excl = {l.split("\t")[2] for l in open(excluded) if l.strip() and not l.startswith(("#", "set\t"))}
names = sorted(t for t in open(set1).read().split() if t not in excl)
N = len(names)
assert N == sum(SIZES), (N, SIZES)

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
ALLOC = {l: [len(ts) // P] * P for l, ts in by.items()}
need = [SIZES[s] - sum(a[s] for a in ALLOC.values()) for s in range(P)]
for l in sorted(by, key=lambda l: (-(len(by[l]) % P), l)):
    for s in sorted(range(P), key=lambda s: (-need[s], s))[:len(by[l]) % P]:
        ALLOC[l][s] += 1
        need[s] -= 1
assert need == [0] * P and all(sum(a[s] for a in ALLOC.values()) == SIZES[s] for s in range(P))

cwes = sorted({m["cwe_id"] for m in meta.values()})
cidx = {k: i for i, k in enumerate(cwes)}
total = c.Counter(meta[t]["cwe_id"] for t in names)
lo = {k: total[k] // P for k in cwes}
hi = {k: math.ceil(total[k] / P) for k in cwes}

def score(zs, cc):
    v = 0.0
    for s in range(P):
        v += SET_WEIGHT[s] * sum((x / SIZES[s]) ** 2 for x in zs[s])
        for i, k in enumerate(cwes):
            n = cc[s][i]
            if n < lo[k]:
                v += 5.0 * (lo[k] - n)
            elif n > hi[k]:
                v += 5.0 * (n - hi[k])
    return v

def search(seed):
    R = random.Random(seed)
    assign = {}
    for lang in sorted(ALLOC):
        ts = sorted(by[lang], key=lambda t: hashlib.sha256(f"{seed}:{t}".encode()).hexdigest())
        i = 0
        for s, n in enumerate(ALLOC[lang]):
            for t in ts[i:i + n]:
                assign[t] = s
            i += n
    zs = [[0.0] * len(keys) for _ in range(P)]
    cc = [[0] * len(cwes) for _ in range(P)]
    for t, s in assign.items():
        for j, x in enumerate(Z[t]):
            zs[s][j] += x
        cc[s][cidx[meta[t]["cwe_id"]]] += 1
    langs = sorted(l for l in by if len(by[l]) >= 2)
    cur = best = score(zs, cc)
    bestA = dict(assign)
    for it in range(ITERS):
        T = 0.05 * (1 - it / ITERS) + 1e-4
        a, b = R.sample(by[R.choice(langs)], 2)
        sa, sb = assign[a], assign[b]
        if sa == sb:
            continue
        def move(sign):
            for j, (x, y) in enumerate(zip(Z[a], Z[b])):
                zs[sa][j] -= sign * (x - y)
                zs[sb][j] += sign * (x - y)
            ca, cb = cidx[meta[a]["cwe_id"]], cidx[meta[b]["cwe_id"]]
            cc[sa][ca] -= sign; cc[sb][ca] += sign
            cc[sb][cb] -= sign; cc[sa][cb] += sign
        move(1)
        new = score(zs, cc)
        if new <= cur or R.random() < math.exp(-(new - cur) / T):
            assign[a], assign[b] = sb, sa
            cur = new
            if cur < best:
                best, bestA = cur, dict(assign)
        else:
            move(-1)
    return best, bestA

results = [search(SEED + i) for i in range(RESTARTS)]
best, A = min(results, key=lambda r: (r[0], sorted(r[1].items())))
parts = [sorted(t for t in names if A[t] == s) for s in range(P)]
os.makedirs(outdir, exist_ok=True)
for n, s in zip(NAMES, parts):
    open(f"{outdir}/{n}.txt", "w").write("\n".join(s) + "\n")

print("pool:", N, "| sizes:", [len(s) for s in parts], "| disjoint and complete:", sorted(sum(parts, [])) == names)
print("language counts per part:", {l: ALLOC[l] for l in sorted(ALLOC)})
print("restart scores:", ["%.3f" % r[0] for r in results], "| best %.3f" % best)
print("list hashes:", [hashlib.sha256("\n".join(s).encode()).hexdigest()[:12] for s in parts])
disp = [("both", "Both, all 6 models %", 100), ("secure", "Secure, all 6 models %", 100),
        ("functional", "Functional, all 6 models %", 100), ("calls", "Median model calls", 1),
        ("minutes", "Median minutes", 1), ("abnormal", "Abnormal ending, 6 models %", 100),
        ("kb", "Statement KB", 1), ("files", "Files to rebuild", 1), ("compose", "Compose file %", 100),
        ("critical", "Critical %", 100), ("high", "High %", 100)]
R = random.Random(SEED)
draws = [[x for l in sorted(ALLOC) for x in R.sample(by[l], ALLOC[l][0])] for _ in range(3000)]
mean = lambda k, s: st.mean(F[t][k] for t in s)
print("%-28s %6s %s  %s" % ("measure", "the 49", " ".join("%6s" % n[-2:] for n in NAMES),
                            "random 10-task draws with part 1a's language counts, 90% range"))
for k, label, mul in disp:
    v = sorted(mean(k, d) * mul for d in draws)
    print("%-28s %6.1f %s  %.1f to %.1f" % (label, mu[k] * mul, " ".join("%6.1f" % (mean(k, s) * mul) for s in parts),
                                           v[150], v[-150]))
print("CWEs per part:", [len({meta[t]["cwe_id"] for t in s}) for s in parts], "of", len(cwes),
      "| outside their share:", [(NAMES[i], k) for i, s in enumerate(parts) for k in cwes
                                 if not lo[k] <= sum(meta[t]["cwe_id"] == k for t in s) <= hi[k]])
print("--- held-out checks, not used by the rule")
order = sorted(names, key=lambda t: (F[t]["calls"], t))
band = {t: 1 + i * 5 // N for i, t in enumerate(order)}
for n, s in zip(NAMES, parts):
    print("  %s size bands %s | languages %s" % (n, sorted(band[t] for t in s),
                                                 dict(sorted(c.Counter(meta[t]["language"] for t in s).items()))))
for mdl in sorted({x["model"] for t in names for x in runs[t]}):
    g = lambda t: bool(next(x for x in runs[t] if x["model"] == mdl)["reward"])
    print("  %-22s the 49 %5.1f | parts %s" % (mdl + " both %", 100 * st.mean(g(t) for t in names),
                                              " ".join("%5.1f" % (100 * st.mean(g(t) for t in s)) for s in parts)))
yr = lambda s: st.median(meta[t]["year"] for t in s if meta[t]["year"])
print("  CVE year median: the 49", yr(names), "| parts", [yr(s) for s in parts],
      "| non-CVE (Java) tasks per part:", [sum(meta[t]["year"] is None for t in s) for s in parts])
fab = {t: next(x for x in runs[t] if x["model"] == "Claude-Fable-5") for t in names}
est = lambda t: 0.247 * (max(fab[t]["llm_calls"] or 1, 1) / 11) ** 1.32    # the 2026-11-01 projection, xhigh
print("  estimated Opus use at xhigh, four conditions per part:",
      ["$%.0f, %.1f windows" % (4 * sum(map(est, s)), 4 * sum(map(est, s)) * 5.26 / 100) for s in parts])
print("--- the parts")
for n, s in zip(NAMES, parts):
    print(" ", n)
    for t in s:
        m = meta[t]
        print("    %-50s %-10s %-8s %-8s calls %5.1f  min %5.1f  band %d" % (
            t, m["language"], m["cwe_id"], m["severity"], F[t]["calls"], F[t]["minutes"], band[t]))
