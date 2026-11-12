#!/usr/bin/env bash
# Usage: live_compactions.sh   For each running task container, prints Claude Code's compaction events so far
# (read-only, from the agent log inside the container), then the proxy hook's last few results.
for c in $(docker ps --format "{{.Names}}" | grep "env-main-1"); do
  echo "== $c"
  docker exec "$c" cat /logs/agent/claude-code.txt 2>/dev/null | python3 -I -c '
import json, sys
n, ev = 0, []
for l in sys.stdin:
    try:
        d = json.loads(l)
    except ValueError:
        continue
    if d.get("type") == "assistant":
        n += 1
    if d.get("type") == "system" and (d.get("subtype") == "compact_boundary" or d.get("compact_result")):
        e = {k: d.get(k) for k in ("subtype", "compact_result", "compact_error") if d.get(k)}
        m = d.get("compact_metadata")
        if m:
            e.update(pre=m.get("pre_tokens"), post=m.get("post_tokens"), secs=round(m.get("duration_ms", 0) / 1000))
        ev.append(e)
    if d.get("type") == "result":
        ev.append({"RESULT": (d.get("result") or "")[:100]})
print("assistant records", n)
for e in ev:
    print("  ", str(e)[:230])'
done
echo "--- hook: last results"
grep -E '"event": "(failure|success)"' ~/lscb/proxy-logs/hook.jsonl | tail -4 | cut -c1-230
