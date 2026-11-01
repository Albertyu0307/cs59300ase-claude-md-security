"""Divide the 150 function-level tasks into three balanced sets of 50 (Set 1 matters most)."""
import collections as c, glob, hashlib, json, math, os, random, re, statistics as st, sys

root, catalog, outdir = sys.argv[1], sys.argv[2], sys.argv[3]
SEED = 20261101
ALLOC = {
    "java": (12, 11, 12), "c": (8, 7, 8), "php": (7, 8, 7), "python": (7, 8, 7),
    "javascript": (7, 8, 7), "go": (7, 6, 7), "cpp": (2, 2, 2),
}
SET_WEIGHT = (3.0, 1.0, 1.0)

meta = {}
for d in sorted(glob.glob(root + "/*_function")):
    t = os.path.basename(d)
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

def features(t):
    r, m = runs[t], meta[t]
    return {
        "both": st.mean(bool(x["reward"]) for x in r), "secure": st.mean(bool(x["secure"]) for x in r),
        "functional": st.mean(bool(x["functional"]) for x in r), "calls": st.median(x["llm_calls"] or 0 for x in r),
        "minutes": st.median(x["time_min"] or 0 for x in r), "abnormal": st.mean(bool(x["exit_reason"]) for x in r),
        "kb": m["kb"], "files": m["files"], "compose": float(m["compose"]),
        "critical": float(m["severity"] == "critical"), "high": float(m["severity"] == "high"),
    }

names = sorted(meta)
F = {t: features(t) for t in names}
keys = list(next(iter(F.values())))
mu = {k: st.mean(F[t][k] for t in names) for k in keys}
sd = {k: st.pstdev(F[t][k] for t in names) or 1 for k in keys}
Z = {t: [(F[t][k] - mu[k]) / sd[k] for k in keys] for t in names}
cwes = sorted({m["cwe_id"] for m in meta.values()})
cidx = {k: i for i, k in enumerate(cwes)}
total = c.Counter(m["cwe_id"] for m in meta.values())
lo = {k: total[k] // 3 for k in cwes}
hi = {k: math.ceil(total[k] / 3) for k in cwes}
SIZE = 50

def score(zs, cc):
    v = 0.0
    for s in range(3):
        v += SET_WEIGHT[s] * sum((x / SIZE) ** 2 for x in zs[s])
        for i, k in enumerate(cwes):
            n = cc[s][i]
            if n < lo[k]:
                v += 5.0 * (lo[k] - n)
            elif n > hi[k]:
                v += 5.0 * (n - hi[k])
        if s == 0:
            v += 5.0 * sum(1 for i in range(len(cwes)) if cc[0][i] == 0)
        if s == 1:
            v += 1.0 * sum(1 for i, k in enumerate(cwes) if total[k] >= 2 and cc[1][i] == 0)
    return v

def search(seed, iters=40000):
    R = random.Random(seed)
    assign = {}
    for lang, parts in ALLOC.items():
        ts = sorted((t for t in names if meta[t]["language"] == lang), key=lambda t: hashlib.sha256(f"{seed}:{t}".encode()).hexdigest())
        i = 0
        for s, n in enumerate(parts):
            for t in ts[i:i + n]:
                assign[t] = s
            i += n
    zs = [[0.0] * len(keys) for _ in range(3)]
    cc = [[0] * len(cwes) for _ in range(3)]
    for t, s in assign.items():
        for j, x in enumerate(Z[t]):
            zs[s][j] += x
        cc[s][cidx[meta[t]["cwe_id"]]] += 1
    by = c.defaultdict(list)
    for t in names:
        by[meta[t]["language"]].append(t)
    langs = sorted(by)
    cur = best = score(zs, cc)
    bestA = dict(assign)
    for it in range(iters):
        T = 0.05 * (1 - it / iters) + 1e-4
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

results = [search(SEED + i) for i in range(12)]
best, A = min(results, key=lambda r: (r[0], sorted(r[1].items())))
sets = [sorted(t for t in names if A[t] == s) for s in range(3)]
os.makedirs(outdir, exist_ok=True)
for i, s in enumerate(sets, 1):
    open(f"{outdir}/set{i}.txt", "w").write("\n".join(s) + "\n")
print("restart scores:", ["%.3f" % r[0] for r in results], "| best %.3f" % best)
print("sizes:", [len(s) for s in sets], "| disjoint and complete:", len(set(sum(sets, []))) == 150)
print("list hashes:", [hashlib.sha256("\n".join(s).encode()).hexdigest()[:12] for s in sets])
disp = [("both","Both, all 6 models %",100),("secure","Secure, all 6 models %",100),("functional","Functional, all 6 models %",100),("calls","Median model calls",1),("minutes","Median minutes",1),("abnormal","Abnormal ending, 6 models %",100),("kb","Statement KB",1),("files","Files to rebuild",1),("compose","Compose file %",100),("critical","Critical %",100),("high","High %",100)]
R = random.Random(SEED)
by = c.defaultdict(list)
for t in names: by[meta[t]["language"]].append(t)
draws = [[x for l, p in ALLOC.items() for x in R.sample(by[l], p[0])] for _ in range(3000)]
mean = lambda k, s: st.mean(F[t][k] for t in s)
print("%-30s %7s %7s %7s %7s  %s" % ("measure", "all150", "set1", "set2", "set3", "random draws, 90% range"))
for k, label, mul in disp:
    v = sorted(mean(k, d) * mul for d in draws)
    print("%-30s %7.1f %7.1f %7.1f %7.1f  %.1f to %.1f" % (label, mu[k]*mul, mean(k, sets[0])*mul, mean(k, sets[1])*mul, mean(k, sets[2])*mul, v[150], v[-150]))
print("--- languages:", [dict(c.Counter(meta[t]["language"] for t in s)) for s in sets])
print("--- CWE (all: set1 set2 set3)")
for k, n in total.most_common():
    print("  %-8s %2d: %2d %2d %2d" % (k, n, *[sum(1 for t in s if meta[t]["cwe_id"] == k) for s in sets]))
print("CWEs covered:", [len({meta[t]["cwe_id"] for t in s}) for s in sets], "| sets 1+2:", len({meta[t]["cwe_id"] for t in sets[0] + sets[1]}))
print("--- held-out checks, not used by the rule")
fab = {t: next(x for x in runs[t] if x["model"] == "Claude-Fable-5") for t in names}
for label, f, mul in (("Fable both %", lambda t: bool(fab[t]["reward"]), 100), ("Fable secure %", lambda t: bool(fab[t]["secure"]), 100), ("Fable functional %", lambda t: bool(fab[t]["functional"]), 100)):
    print("  %-20s all %.1f | %s" % (label, 100 * st.mean(f(t) for t in names), ["%.1f" % (mul * st.mean(f(t) for t in s)) for s in sets]))
for m in sorted({x["model"] for t in names for x in runs[t]}):
    g = lambda t: bool(next(x for x in runs[t] if x["model"] == m)["reward"])
    print("  %-20s all %.1f | %s" % (m + " both %", 100 * st.mean(g(t) for t in names), ["%.1f" % (100 * st.mean(g(t) for t in s)) for s in sets]))
yr = lambda s: st.median(meta[t]["year"] for t in s if meta[t]["year"])
print("  CVE year median: all", yr(names), [yr(s) for s in sets])
print("  both % by language, all vs set1:", {l: ("%.0f" % (100*st.mean(F[t]["both"] for t in by[l])), "%.0f" % (100*st.mean(F[t]["both"] for t in sets[0] if meta[t]["language"] == l))) for l in ALLOC})
est = lambda t: 0.247 * (max(next(x for x in runs[t] if x["model"] == "Claude-Fable-5")["llm_calls"] or 1, 1) / 11) ** 1.32
print("--- estimated usage per set, four conditions: ", ["$%.0f, %.1f windows" % (4 * sum(map(est, s)), 4 * sum(map(est, s)) * 5.26 / 100) for s in sets])
print("--- test tasks:", {t: next(i + 1 for i, s in enumerate(sets) if t in s) for t in ("cve-2022-39213_function", "cve-2015-3902_function")})
print("largest tasks by calls in set 1:", sorted(sets[0], key=lambda t: -F[t]["calls"])[:3], "| cve-2023-4683_function in set", next(i + 1 for i, s in enumerate(sets) if "cve-2023-4683_function" in s))
