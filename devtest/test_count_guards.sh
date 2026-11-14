#!/usr/bin/env bash
# Tests qwen_hook.py's three count guards (2026-11-12, after Set 1 task 9 baseline) with a throwaway proxy on port
# 4012 whose upstream is fake_openai.py, which enforces the 65,536-token window like Purdue. No Purdue requests.
#   A (session 1): a conversation grows by about 90,000 characters, and that request's reply reports a false count
#      (26,636 prompt tokens, 1 completion token), then the same request is sent again, as Claude Code retries.
#      Guard 2: the false count is not learned, so the retry fits.
#   B (session 2, same system prompt and first message): guard 1, its first request must not use session 1's counts.
#      Then a false count with 5 completion tokens, which guard 2 lets through, makes the next request too big: 400.
#      Guard 3: the same request sent again is sized cautiously and fits, and the next one uses a real count again.
# Usage, in the VM:  HOOK_SRC=~/lscb/qwen_hook.py ~/lscb/devtest/test_count_guards.sh
here=$(cd "$(dirname "$0")" && pwd); cd "$here" || exit 1
rm -f up-guards.jsonl hook-guards.jsonl
FAKE_WINDOW=65536 FAKE_BOGUS="BOGUS1:26636:1,BOGUS5:26636:5" python3 -I fake_openai.py 4320 up-guards.jsonl & up=$!
cp "${HOOK_SRC:-$HOME/lscb/qwen_hook.py}" qwen_hook.py
sed -e 's#https://genai.rcac.purdue.edu/api#http://127.0.0.1:4320#' ~/lscb/litellm.yaml > litellm-guards.yaml
GENAI_API_KEY=fake LITELLM_MASTER_KEY=sk-test PROXY_HOOK_LOG="$here/hook-guards.jsonl" \
  ~/lscb/proxy-venv/bin/litellm --config litellm-guards.yaml --host 127.0.0.1 --port 4012 > proxy-guards.log 2>&1 & px=$!
for i in $(seq 60); do curl -sf -m 2 http://127.0.0.1:4012/health/liveliness >/dev/null && break; sleep 1; done
python3 -I - <<'PY'
import json, time, urllib.request, urllib.error
FILL = "x = 1  # filler line\n"
u1 = "Task: fix the function.\n" + FILL * 3000          # about 63,000 characters
def big(marker): return marker + "\n" + FILL * 4300  # about 90,000 characters, like reading a large file
def send(step, session, msgs):
    body = {"model": "qwen3.8:27b", "max_tokens": 8192, "stream": True, "system": "You are a test agent.",
            "metadata": {"user_id": json.dumps({"device_id": "test", "account_uuid": "", "session_id": session})},
            "messages": msgs}
    req = urllib.request.Request("http://127.0.0.1:4012/v1/messages", data=json.dumps(body).encode(), headers={
        "Authorization": "Bearer sk-test", "content-type": "application/json", "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            out = r.read().decode(errors="replace")
            status = "error-in-stream" if '"type": "error"' in out or '"type":"error"' in out else r.status
    except urllib.error.HTTPError as e:
        status = e.code
    print(f"{step}: client got {status}", flush=True)
    time.sleep(1)
S1, S2 = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
a = {"role": "assistant", "content": "Reading the file."}
A2 = [{"role": "user", "content": u1}, a, {"role": "user", "content": big("BOGUS1")}]
send("A1", S1, [{"role": "user", "content": u1}])
send("A2 (reply reports 26,636 prompt tokens, 1 completion token)", S1, A2)
send("A3 (A2 again, as Claude Code retries)", S1, A2)
B2 = [{"role": "user", "content": u1}, a, {"role": "user", "content": big("BOGUS5")}]
B3 = B2 + [{"role": "assistant", "content": "Next."}, {"role": "user", "content": FILL * 50}]
B5 = B3 + [{"role": "assistant", "content": "Next."}, {"role": "user", "content": FILL * 50}]
send("B1 (session 2, same start as A1)", S2, [{"role": "user", "content": u1}])
send("B2 (reply reports 26,636 prompt tokens, 5 completion tokens)", S2, B2)
send("B3 (grown slightly)", S2, B3)
send("B4 (B3 again, as Claude Code retries)", S2, B3)
send("B5 (grown slightly)", S2, B5)
PY
sleep 2
kill $px $up 2>/dev/null; wait 2>/dev/null
echo "--- hook log: request estimates and outcomes (true = the fake's real prompt count)"
python3 -I - "$here/hook-guards.jsonl" "$here/up-guards.jsonl" <<'PY'
import json, sys
up = [json.loads(l) for l in open(sys.argv[2])]
for l in open(sys.argv[1]):
    r = json.loads(l)
    if r["event"] == "request":
        print(f"request  session {str(r.get('session'))[:8]} conv {r.get('conv')} chars {r['chars']:>6} est {r['est_prompt']:>6} "
              f"({r['estimated']}) max_tokens {r['after']['max_tokens']}")
    elif r["event"] == "success":
        print(f"success  conv {r.get('conv')} prompt_tokens {(r.get('usage') or {}).get('prompt_tokens')} "
              f"completion {(r.get('usage') or {}).get('completion_tokens')} learned {r.get('learned')}")
    elif r["event"] == "failure":
        print(f"failure  conv {r.get('conv')} status {r.get('status')} context_window {r.get('context_window')}")
print("--- upstream (fake Purdue)")
for u in up:
    print(f"call {u['call']}: max_tokens {u.get('max_tokens')} true_prompt {u.get('true_prompt')} -> {u.get('status')}"
          + (f" bogus usage {u['bogus_usage']}" if u.get("bogus_usage") else ""))
PY
grep -iE "traceback" proxy-guards.log | head -3
