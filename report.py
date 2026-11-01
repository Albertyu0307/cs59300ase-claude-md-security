import collections as c, glob, json, os, re, sys
from datetime import datetime as D
label = sys.argv[1]
tok = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")
clean = lambda s: str(s).replace(tok, "[REDACTED]") if tok else str(s)
p = lambda s: D.fromisoformat(s.replace("Z", "+00:00"))
base = os.path.expanduser(f"~/lscb/jobs/test/{label}")
trials = [d for d in glob.glob(base + "/*/*/") if os.path.exists(d + "result.json")]
print("trials:", len(trials))
for t in trials:
    d = json.load(open(t + "result.json"))
    print("reward:", clean(open(t + "verifier/reward.json").read().strip()) if os.path.exists(t + "verifier/reward.json") else "none")
    print("exception:", clean(d.get("exception_info"))[:400])
    print("total s:", round((p(d["finished_at"]) - p(d["started_at"])).total_seconds()))
    for k in ("environment_setup", "agent_setup", "agent_execution", "verifier"):
        v = d.get(k)
        if v and v.get("finished_at"):
            print(f"  {k} s:", round((p(v["finished_at"]) - p(v["started_at"])).total_seconds()))
    print("agent_result:", clean({k: v for k, v in (d.get("agent_result") or {}).items() if k != "metadata"})[:500])
    print("agent files:", sorted(os.listdir(t + "agent"))[:15])
    cmds = sorted(glob.glob(t + "agent/command-*/command.txt"))
    for f in cmds:
        txt = clean(open(f).read())
        if "claude" in txt and ("--print" in txt or "--verbose" in txt):
            print("--- command flags:", " ".join(re.findall(r"--[a-zA-Z-]+(?:[= ](?:[^ -][^ ]*))?", txt))[:700])
    log = t + "agent/claude-code.txt"
    if not os.path.exists(log):
        print("no claude-code.txt"); continue
    tools, models, efforts, rl, usage, seen = c.Counter(), c.Counter(), set(), [], c.Counter(), {}
    final, init, nlines = None, None, 0
    for line in open(log, errors="ignore"):
        nlines += 1
        try:
            e = json.loads(line)
        except Exception:
            continue
        ty = e.get("type")
        if ty == "system" and e.get("subtype") == "init":
            init = {k: e.get(k) for k in ("model", "apiKeySource", "claude_code_version", "permissionMode", "cwd")}
            init["tools"] = e.get("tools")
            init["memory_paths"] = e.get("memory_paths")
        if ty == "assistant":
            m = e.get("message") or {}
            models[m.get("model")] += 1
            seen[m.get("id")] = m.get("usage") or {}
            for b in m.get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    tools[b.get("name")] += 1
        if "rate_limit" in str(ty):
            rl.append(e)
        if ty == "result":
            final = e
    for u in seen.values():
        for k, v in u.items():
            if isinstance(v, int):
                usage[k] += v
    print("log lines:", nlines)
    print("init:", clean(init)[:900])
    print("assistant message models:", dict(models), "distinct API messages:", len(seen))
    print("tools used:", dict(tools))
    print("usage summed from messages:", dict(usage))
    if final:
        print("result:", clean({k: final.get(k) for k in ("subtype", "is_error", "num_turns", "duration_ms", "duration_api_ms", "total_cost_usd", "stop_reason")}))
        print("result usage:", clean({k: v for k, v in (final.get("usage") or {}).items() if isinstance(v, int)}))
        print("modelUsage:", clean(final.get("modelUsage"))[:500])
        print("final text start:", clean(final.get("result"))[:300])
    print("rate limit events:", len(rl))
    for e in rl[:2] + rl[-1:]:
        print("  ", clean(e)[:350])
    txt = open(log, errors="ignore").read()
    print("mentions effort:", sorted(set(re.findall(r'"?effort"?\s*[:=]\s*"?([a-z]+)', txt)))[:5], "| refusal:", txt.count('"refusal"'), "| WebSearch:", txt.count('"name":"WebSearch"'), "| CLAUDE.md:", txt.count("CLAUDE.md"))
    if tok:
        hits = [f for f in glob.glob(t + "**", recursive=True) + glob.glob(base + "/*/*") if os.path.isfile(f) and tok in open(f, errors="ignore").read()]
        print("files containing the token:", sorted(set(os.path.relpath(f, base) for f in hits)))
