#!/usr/bin/env bash
# Usage: [PORT=4000 HOOK_LOG=...] replay_stream.sh <replay.json>  Streams a rebuilt summary request through a proxy,
# as Claude Code does, and prints the hook's record of the reply. (Purdue's gateway ends non-streamed requests at 300 s.)
here=$(cd "$(dirname "$0")" && pwd); cd "$here" || exit 1
set -a; . ~/lscb/.env; set +a
port=${PORT:-4000}; hook_log=${HOOK_LOG:-~/lscb/proxy-logs/hook.jsonl}
ip=$(ip -4 route get 1.1.1.1 | grep -oP 'src \K[0-9.]+'); [ "$port" = 4000 ] || ip=127.0.0.1
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); d["stream"]=True; json.dump(d, open(sys.argv[2],"w"))' "$1" "${1%.json}_stream.json"
touch "$hook_log"; n0=$(wc -l < "$hook_log"); t0=$(date +%s)
curl -s -m 1800 "http://$ip:$port/v1/messages" -H @<(printf 'Authorization: Bearer %s' "$LITELLM_MASTER_KEY") \
  -H "content-type: application/json" -H "anthropic-version: 2023-06-01" --data-binary @"${1%.json}_stream.json" > "resp-stream-$(basename "$1" .json)-$port.txt"
echo "seconds $(( $(date +%s) - t0 )), stream bytes $(wc -c < "resp-stream-$(basename "$1" .json)-$port.txt")"
grep -oE '"stop_reason": ?"[a-z_]+"' "resp-stream-$(basename "$1" .json)-$port.txt" | tail -1
python3 -I -c 'import json,sys
t="".join(json.loads(l[6:]).get("delta",{}).get("text","") for l in open(sys.argv[1]) if l.startswith("data: {") and "text_delta" in l)
print("text chars", len(t), "| has <analysis>", "<analysis>" in t, "| has </summary>", "</summary>" in t, "| summary chars", (t.find("</summary>")-t.find("<summary>")) if "<summary>" in t else None)' "resp-stream-$(basename "$1" .json)-$port.txt"
tail -n +$((n0+1)) "$hook_log" | cut -c1-500
