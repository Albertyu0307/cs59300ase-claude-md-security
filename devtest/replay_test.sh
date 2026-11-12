#!/usr/bin/env bash
# Sends Q4's rebuilt summary request to Purdue twice, at the same time:
#   A: old settings (medium effort, 16,384 cap), through a throwaway proxy on port 4001 whose hook changes nothing.
#   B: the fix, through the live proxy on port 4000 (hook: low effort for summaries, 32,768 cap).
here=$(cd "$(dirname "$0")" && pwd); cd "$here" || exit 1
set -a; . ~/lscb/purdue.env; . ~/lscb/.env; set +a
sess=$(ls ~/lscb/jobs/test/qwen-t4-large-medium/*/*/agent/sessions/projects/-app/*.jsonl | head -1)
python3 -I build_replay.py "$sess" compact_prompt.txt 10 medium 16384 replay_A.json || exit 1
python3 -I build_replay.py "$sess" compact_prompt.txt 10 medium 8192 replay_B.json || exit 1
rm -f hook-A.jsonl
cp ~/lscb/qwen_hook.py . && cp ~/lscb/litellm.yaml litellm-A.yaml
PROXY_HOOK_LOG="$here/hook-A.jsonl" PROXY_OUTPUT_CAP=16384 PROXY_SUMMARY_EFFORT=medium \
  ~/lscb/proxy-venv/bin/litellm --config litellm-A.yaml --host 127.0.0.1 --port 4001 > proxy-A.log 2>&1 & pa=$!
for i in $(seq 60); do curl -sf -m 2 http://127.0.0.1:4001/health/liveliness >/dev/null && break; sleep 1; done
ip=$(ip -4 route get 1.1.1.1 | grep -oP 'src \K[0-9.]+')
auth() { printf 'Authorization: Bearer %s' "$LITELLM_MASTER_KEY"; }
send() {  # <port> <file> <label>
  local t0=$(date +%s)
  curl -s -m 1500 "http://$1:$2/v1/messages" -H @<(auth) -H "content-type: application/json" -H "anthropic-version: 2023-06-01" \
    --data-binary @"$3" > "resp-$4.json"
  python3 -I -c 'import json,sys
d=json.load(open(sys.argv[1])); c=d.get("content") or []
th=sum(len(b.get("thinking") or "") for b in c if b.get("type")=="thinking"); tx="".join(b.get("text") or "" for b in c if b.get("type")=="text")
print(sys.argv[2], "seconds", sys.argv[3], "stop", d.get("stop_reason"), "usage", d.get("usage"), "thinking_chars", th, "text_chars", len(tx),
      "analysis_chars", (tx.find("</analysis>")-tx.find("<analysis>")) if "<analysis>" in tx else None,
      "summary_chars", (tx.find("</summary>")-tx.find("<summary>")) if "<summary>" in tx else None, "error", str(d.get("error"))[:300])' \
    "resp-$4.json" "$4" "$(( $(date +%s) - t0 ))"
}
send 127.0.0.1 4001 replay_A.json A & sa=$!
send "$ip" 4000 replay_B.json B & sb=$!
wait $sa $sb
kill $pa 2>/dev/null
echo "--- hook log A (old settings)"; grep success hook-A.jsonl | cut -c1-400
echo "--- hook log B (live proxy, last 2 lines)"; tail -2 ~/lscb/proxy-logs/hook.jsonl | cut -c1-400
