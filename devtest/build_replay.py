"""Rebuild the summary request Claude Code sent when Q4 first compacted, from Q4's session log.
Usage: build_replay.py <session.jsonl> <compact_prompt.txt> <n_requests_before> <effort> <max_tokens> <out.json>
Keeps the conversation as Claude Code resends it (text, tool calls and tool results; earlier thinking is not resent),
then appends the summary prompt to the last user message, as Claude Code does. No system prompt (not stored)."""
import json, sys

sess, prompt_file, n_before, effort, max_tokens, out = sys.argv[1:]
n_before = int(n_before)
rows = [json.loads(l) for l in open(sess) if l.strip().startswith("{")]
msgs, seen, n_assist = [], {}, 0
for r in rows:
    t = r.get("type")
    if t == "assistant" and r["message"].get("model") != "<synthetic>":
        m = r["message"]
        mid = m.get("id")
        if mid not in seen:
            n_assist += 1
            if n_assist > n_before:
                break
            seen[mid] = {"role": "assistant", "content": []}
            msgs.append(seen[mid])
        for b in m.get("content") or []:
            if b.get("type") == "text" and b.get("text", "").strip():
                seen[mid]["content"].append({"type": "text", "text": b["text"]})
            elif b.get("type") == "tool_use":
                seen[mid]["content"].append({"type": "tool_use", "id": b["id"], "name": b["name"], "input": b.get("input") or {}})
    elif t == "user" and not r.get("isMeta"):
        c = r["message"].get("content")
        blocks = [{"type": "text", "text": c}] if isinstance(c, str) else [
            {k: v for k, v in b.items() if k in ("type", "tool_use_id", "content", "is_error", "text")} for b in c or []]
        if msgs and msgs[-1]["role"] == "user":
            msgs[-1]["content"] += blocks
        else:
            msgs.append({"role": "user", "content": blocks})
msgs = [m for m in msgs if m["content"]]
assert msgs[-1]["role"] == "user", "conversation must end with tool results"
msgs[-1]["content"].append({"type": "text", "text": open(prompt_file).read()})
tools = [{"name": n, "description": f"{n} tool", "input_schema": {"type": "object", "additionalProperties": True}} for n in
         sorted({b["name"] for m in msgs if m["role"] == "assistant" for b in m["content"] if b["type"] == "tool_use"})]
body = {"model": "qwen3.8:27b", "max_tokens": int(max_tokens), "stream": False, "thinking": {"type": "adaptive"},
        "output_config": {"effort": effort}, "tools": tools, "messages": msgs}
json.dump(body, open(out, "w"))
print(out, "messages", len(msgs), "chars", len(json.dumps(msgs)), "tools", [t["name"] for t in tools])
