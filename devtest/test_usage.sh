#!/usr/bin/env bash
# Tests the output-count change: the fake upstream returns 5,000 characters of reasoning (1,666 reasoning tokens,
# 1,682 completion tokens); Claude Code should be told about 1,682 - 5,000/5.0 = 682 output tokens.
here=$(cd "$(dirname "$0")" && pwd); cd "$here" || exit 1
rm -f up-usage.jsonl hook-usage.jsonl
FAKE_THINK_CHARS=5000 python3 -I fake_openai.py 4302 up-usage.jsonl & up=$!
cp "${HOOK_SRC:-$HOME/lscb/qwen_hook.py}" qwen_hook.py && sed -e 's#https://genai.rcac.purdue.edu/api#http://127.0.0.1:4302#' ~/lscb/litellm.yaml > litellm-usage.yaml
GENAI_API_KEY=fake LITELLM_MASTER_KEY=sk-test PROXY_HOOK_LOG="$here/hook-usage.jsonl" \
  ~/lscb/proxy-venv/bin/litellm --config litellm-usage.yaml --host 127.0.0.1 --port 4004 > proxy-usage.log 2>&1 & px=$!
for i in $(seq 60); do curl -sf -m 2 http://127.0.0.1:4004/health/liveliness >/dev/null && break; sleep 1; done
for stream in true false; do
  curl -s -m 30 http://127.0.0.1:4004/v1/messages -H "Authorization: Bearer sk-test" -H "content-type: application/json" -H "anthropic-version: 2023-06-01" \
    -d "{\"model\":\"qwen3.8:27b\",\"max_tokens\":8192,\"stream\":$stream,\"thinking\":{\"type\":\"adaptive\"},\"output_config\":{\"effort\":\"medium\"},\"messages\":[{\"role\":\"user\",\"content\":\"Reply OK.\"}]}" > resp-usage-$stream.txt
  echo "stream=$stream: client sees $(grep -oE '"usage": ?\{[^}]*\}' resp-usage-$stream.txt | tail -1) | thinking chars received $(python3 -c 'import sys,re; t=open(sys.argv[1]).read(); print(t.count("t"*100) and len(max(re.findall("t{100,}", t), key=len)))' resp-usage-$stream.txt) | text OK present: $(grep -c '"OK"\|"text": "OK"\|text_delta", "text": "OK' resp-usage-$stream.txt)"
done
echo "--- hook log"; grep -E "usage_adjust|\"event\": \"success\"" hook-usage.jsonl | cut -c1-220
kill $px $up 2>/dev/null; wait 2>/dev/null
grep -iE "traceback|error" proxy-usage.log | head -3
