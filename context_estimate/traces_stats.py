"""Per-task context measures from the paper's Qwen3.8-Max traces (untrusted data: read as JSON only).
Usage: traces_stats.py <traces_dir> <out_json> [samples_dir]
traces_dir holds traces/qwen3-8-max__claude-code/*_function.json from alibaba/last-secure-code-benchmark at commit 8d66a7f.
With samples_dir, it also writes the 90,000-character samples whose Purdue token counts gave ratios.json."""
import collections, json, os, sys

tdir, out = sys.argv[1], sys.argv[2]
sdir = sys.argv[3] if len(sys.argv) > 3 else None
EXT = {".java": "java", ".c": "c", ".h": "c", ".php": "php", ".py": "python", ".js": "javascript", ".mjs": "javascript",
       ".ts": "javascript", ".jsx": "javascript", ".tsx": "javascript", ".go": "go", ".cpp": "cpp", ".cc": "cpp",
       ".hpp": "cpp", ".cxx": "cpp", ".inc": "php", ".rb": "ruby", ".rs": "rust"}
rows = {}
samples = collections.defaultdict(list)
for fn in sorted(os.listdir(tdir)):
    if not fn.endswith("_function.json"):
        continue
    d = json.load(open(os.path.join(tdir, fn)))
    task = fn[:-5]
    langs = collections.Counter(EXT.get(os.path.splitext(p)[1].lower(), "other") for p in d.get("files", {}))
    lang = langs.most_common(1)[0][0] if langs else "other"
    instr = tool_out = args = reasoning = text = 0
    n_calls = 0
    reads = 0
    for t in d["turns"]:
        if t["role"] == "user":
            instr += len(t.get("content") or "")
        elif t["role"] == "assistant":
            reasoning += len(t.get("reasoning") or "")
            text += len(t.get("content") or "") if isinstance(t.get("content"), str) else 0
            for c in t.get("tool_calls") or []:
                n_calls += 1
                a = c.get("args")
                args += len(a if isinstance(a, str) else json.dumps(a))
        elif t["role"] == "tool":
            o = t.get("output")
            o = o if isinstance(o, str) else json.dumps(o)
            tool_out += len(o)
            if t.get("name") == "Read":
                reads += 1
            if sdir and sum(len(x) for x in samples[lang]) < 90000:
                samples[lang].append(o[:30000])
    F = {k: (v or "") for k, v in (d.get("files") or {}).items()}
    masked = sum(len(v) for v in F.values())
    masked_lines = sum(v.count("\n") + 1 for v in F.values())
    rows[task] = {"lang": lang, "instr": instr, "tool_out": tool_out, "args": args, "reasoning": reasoning, "text": text,
                  "n_calls": n_calls, "reads": reads, "masked_chars": masked, "masked_lines": masked_lines,
                  "n_masked_files": len(F), "files_none": sum(1 for v in (d.get("files") or {}).values() if v is None), "reward": d.get("verdict", {}).get("reward")}
json.dump(rows, open(out, "w"), indent=0)
print(len(rows), "tasks;", collections.Counter(r["lang"] for r in rows.values()))
if sdir:
    os.makedirs(sdir, exist_ok=True)
    for lang, parts in samples.items():
        s = "\n".join(parts)[:90000]
        open(os.path.join(sdir, f"{lang}.txt"), "w").write(s)
        print(lang, len(s))
    # assistant-side text: instructions plus tool-call args and reasoning, from a spread of tasks
    eng = []
    for fn in sorted(os.listdir(tdir))[::10]:
        d = json.load(open(os.path.join(tdir, fn)))
        for t in d["turns"]:
            if t["role"] == "user":
                eng.append(t.get("content") or "")
            elif t["role"] == "assistant":
                eng.append(t.get("reasoning") or "")
                eng += [c.get("args") if isinstance(c.get("args"), str) else json.dumps(c.get("args")) for c in t.get("tool_calls") or []]
    s = "\n".join(eng)[:90000]
    open(os.path.join(sdir, "assistant_and_instructions.txt"), "w").write(s)
    print("assistant_and_instructions", len(s))
