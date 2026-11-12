#!/usr/bin/env bash
# Tests qwen_hook.py with a throwaway proxy on port 4001 whose upstream is fake_openai.py. No Purdue requests.
here=$(cd "$(dirname "$0")" && pwd); cd "$here" || exit 1
rm -f up.jsonl hook-test.jsonl
python3 -I fake_openai.py 4300 up.jsonl & up=$!
cp ${HOOK_SRC:-~/lscb/qwen_hook.py} qwen_hook.py
sed -e 's#https://genai.rcac.purdue.edu/api#http://127.0.0.1:4300#' ~/lscb/litellm.yaml > litellm-test.yaml
grep -q "qwen_hook" litellm-test.yaml || { echo "litellm.yaml has no callbacks line" >&2; kill $up; exit 1; }
GENAI_API_KEY=fake LITELLM_MASTER_KEY=sk-test PROXY_HOOK_LOG="$here/hook-test.jsonl" \
  ~/lscb/proxy-venv/bin/litellm --config litellm-test.yaml --host 127.0.0.1 --port 4001 > proxy-test.log 2>&1 & px=$!
for i in $(seq 60); do curl -sf -m 2 http://127.0.0.1:4001/health/liveliness >/dev/null && break; sleep 1; done
marker="Your task is to create a detailed summary of the conversation so far, paying close attention."
for kind in normal summary; do for stream in false true; do
  text="Reply OK."; [ $kind = summary ] && text="CRITICAL: Respond with TEXT ONLY. $marker"
  curl -s -m 30 http://127.0.0.1:4001/v1/messages -H "Authorization: Bearer sk-test" -H "content-type: application/json" \
    -H "anthropic-version: 2023-06-01" -d "{\"model\":\"qwen3.8:27b\",\"max_tokens\":8192,\"stream\":$stream,\"thinking\":{\"type\":\"adaptive\"},\"output_config\":{\"effort\":\"medium\"},\"messages\":[{\"role\":\"user\",\"content\":\"$text\"}]}" \
    | head -c 300 | tr '\n' ' '; echo "  <- $kind stream=$stream"
done; done
python3 -c 'import json; print(json.dumps({"model":"qwen3.8:27b","max_tokens":8192,"stream":True,"messages":[{"role":"user","content":"x = 1  # filler line\n"*7000}]}))' > big_body.json
python3 -c 'import json; print(json.dumps({"model":"qwen3.8:27b","max_tokens":8192,"stream":True,"messages":[{"role":"user","content":"x = 1  # filler line\n"*7000},{"role":"assistant","content":"ok"},{"role":"user","content":"y = 2  # more\n"*1500}]}))' > big_body2.json
for b in big_body.json big_body.json big_body2.json; do   # 140,000 characters, twice, then the same conversation grown by 21,000
  curl -s -m 30 http://127.0.0.1:4001/v1/messages -H "Authorization: Bearer sk-test" -H "content-type: application/json" \
    -H "anthropic-version: 2023-06-01" --data-binary @$b > /dev/null
  echo "  <- $b"
done
sleep 2
echo "--- what the upstream received"; cat up.jsonl
echo "--- hook log"; cat hook-test.jsonl
kill $px $up 2>/dev/null; wait 2>/dev/null
grep -iE "error|exception" proxy-test.log | head -5
