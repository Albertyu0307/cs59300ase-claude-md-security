"""A fake OpenAI chat-completions upstream that records what the LiteLLM proxy forwards.
Usage: fake_openai.py <port> <log.jsonl>"""
import json, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import os
port, log_path = int(sys.argv[1]), sys.argv[2]
FAIL_FIRST = int(os.environ.get("FAIL_FIRST", "0"))   # answer the first N requests with Purdue's 400 "Model not found"
calls = [0]
THINK = "t" * int(os.environ.get("FAKE_THINK_CHARS", "11"))   # reasoning text to send back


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
        with open(log_path, "a") as f:
            f.write(json.dumps(rec) + "\n")
        if calls[0] <= FAIL_FIRST:
            self.send_response(400); self.send_header("content-type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps({"detail": "Model not found"}).encode()); return
        pt = max(17, len(json.dumps(msgs)) // 3)   # a plausible prompt size, so the hook can calibrate
        rt = max(1, len(THINK) // 3)
        usage = {"prompt_tokens": pt, "completion_tokens": rt + 16, "total_tokens": pt + rt + 16, "completion_tokens_details": {"reasoning_tokens": rt}}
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
