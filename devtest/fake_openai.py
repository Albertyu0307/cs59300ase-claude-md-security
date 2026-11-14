"""A fake OpenAI chat-completions upstream that records what the LiteLLM proxy forwards.
Usage: fake_openai.py <port> <log.jsonl>"""
import json, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import os
port, log_path = int(sys.argv[1]), sys.argv[2]
FAIL_FIRST = int(os.environ.get("FAIL_FIRST", "0"))   # answer the first N requests with Purdue's 400 "Model not found"
calls = [0]
THINK = "t" * int(os.environ.get("FAKE_THINK_CHARS", "11"))   # reasoning text to send back
# FAKE_WINDOW: reject prompt + max_tokens above this with vLLM's 400, as Purdue does (0 = off).
WINDOW = int(os.environ.get("FAKE_WINDOW", "0"))
# FAKE_BOGUS: "MARKER:prompt_tokens:completion_tokens,...": the first request containing MARKER gets this usage instead
# of its real one, like the abandoned requests of Set 1 task 9 baseline (2026-11-12).
BOGUS = {m: (int(p), int(c)) for m, p, c in (x.split(":") for x in os.environ.get("FAKE_BOGUS", "").split(",") if x)}
bogus_used = set()


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        rec = {k: body.get(k) for k in ("model", "max_tokens", "max_completion_tokens", "reasoning_effort", "stream", "temperature", "chat_template_kwargs")}
        rec["keys"] = sorted(body.keys())
        msgs = body.get("messages") or []
        rec["n_messages"] = len(msgs)
        last = msgs[-1].get("content") if msgs else ""
        rec["last_start"] = (last if isinstance(last, str) else json.dumps(last))[:80]
        calls[0] += 1
        rec["call"] = calls[0]
        if calls[0] <= FAIL_FIRST:
            with open(log_path, "a") as f:
                f.write(json.dumps(rec) + "\n")
            self.send_response(400); self.send_header("content-type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps({"detail": "Model not found"}).encode()); return
        pt = max(17, len(json.dumps(msgs)) // 3)   # a plausible prompt size, so the hook can calibrate
        rt = max(1, len(THINK) // 3)
        usage = {"prompt_tokens": pt, "completion_tokens": rt + 16, "total_tokens": pt + rt + 16, "completion_tokens_details": {"reasoning_tokens": rt}}
        mt = body.get("max_tokens") or body.get("max_completion_tokens") or 0
        rec.update(true_prompt=pt, status=200)
        if WINDOW and pt + mt > WINDOW:
            rec["status"] = 400
            with open(log_path, "a") as f:
                f.write(json.dumps(rec) + "\n")
            msg = (f"This model's maximum context length is {WINDOW} tokens. However, you requested {mt} output tokens and "
                   f"your prompt contains at least {WINDOW - mt + 1} input tokens, for a total of at least {WINDOW + 1} tokens.")
            self.send_response(400); self.send_header("content-type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps({"detail": "litellm.ContextWindowExceededError: litellm.BadRequestError: "
                "ContextWindowExceededError: Hosted_vllmException - " + json.dumps({"error": {"message": msg,
                "type": "BadRequestError", "param": "input_tokens", "code": 400}})}).encode()); return
        text = json.dumps(msgs)
        for m, (bp, bc) in BOGUS.items():
            if m in text and m not in bogus_used:
                bogus_used.add(m)
                usage = {"prompt_tokens": bp, "completion_tokens": bc, "total_tokens": bp + bc, "completion_tokens_details": {"reasoning_tokens": 1}}
                rec["bogus_usage"] = [bp, bc]
        with open(log_path, "a") as f:
            f.write(json.dumps(rec) + "\n")
        if body.get("stream"):
            self.send_response(200); self.send_header("content-type", "text/event-stream"); self.end_headers()
            for d in ({"role": "assistant", "reasoning_content": THINK}, {"content": "OK"}):
                self.wfile.write(("data: " + json.dumps({"id": "c1", "object": "chat.completion.chunk", "model": body.get("model"),
                                  "choices": [{"index": 0, "delta": d, "finish_reason": None}]}) + "\n\n").encode())
            self.wfile.write(("data: " + json.dumps({"id": "c1", "object": "chat.completion.chunk", "model": body.get("model"),
                              "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": usage}) + "\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")
        else:
            self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps({"id": "c1", "object": "chat.completion", "model": body.get("model"),
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "OK", "reasoning_content": THINK}, "finish_reason": "stop"}],
                "usage": usage}).encode())


ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
