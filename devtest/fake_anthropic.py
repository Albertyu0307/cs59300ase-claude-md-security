"""A fake Anthropic Messages endpoint for testing Claude Code's compaction behaviour without a real model.
Usage: fake_anthropic.py <port> <log.jsonl> <reported_input_tokens> [turns]
The first normal request gets a Bash tool call ("echo hi") and reports <reported_input_tokens> input tokens,
so Claude Code believes its context is that large. Later normal requests get a short final answer.
Every request is logged (fields Claude Code sends, the system prompt's start and the last message's start)."""
import json, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

port, log_path, reported = int(sys.argv[1]), sys.argv[2], int(sys.argv[3])
import os
MARKERS = [m for m in os.environ.get("FAKE_MARKERS", "").split("|") if m]   # sentences to locate in each request
TURNS = int(sys.argv[4]) if len(sys.argv) > 4 else 6   # tool calls before the final answer; the last reports <reported>
# FAKE_COMMANDS: a JSON file with a list of shell commands, issued in order as the Bash tool calls (replaces "echo hi")
COMMANDS = json.load(open(os.environ["FAKE_COMMANDS"])) if os.environ.get("FAKE_COMMANDS") else None
if COMMANDS:
    TURNS = len(COMMANDS)
lock = threading.Lock()
state = {"normal": 0}


def text_of(content):
    if isinstance(content, str):
        return content
    out = []
    for b in content or []:
        if b.get("type") == "text":
            out.append(b.get("text", ""))
        elif b.get("type") == "tool_result":
            c = b.get("content")
            out.append(c if isinstance(c, str) else json.dumps(c))
    return "\n".join(out)


def is_compaction(body):
    last = body.get("messages", [])[-1] if body.get("messages") else {}
    t = text_of(last.get("content")).lower()
    return "summary" in t and ("conversation" in t or "compact" in t)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers()
        self.wfile.write(b'{"data": []}')

    def do_HEAD(self):
        self.send_response(200); self.end_headers()

    def do_POST(self):
        n = int(self.headers.get("content-length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")
        path = self.path.split("?")[0]
        if path.endswith("/count_tokens"):
            self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps({"input_tokens": 1000}).encode()); return
        comp = is_compaction(body)
        sysp = body.get("system")
        sys_text = sysp if isinstance(sysp, str) else "\n".join(b.get("text", "") for b in sysp or [])
        msgs = body.get("messages", [])
        with lock:
            if not comp:
                state["normal"] += 1
            k = state["normal"]
            rec = {"path": self.path, "compaction": comp, "normal_index": None if comp else k,
                   "model": body.get("model"), "max_tokens": body.get("max_tokens"), "stream": body.get("stream"),
                   "thinking": body.get("thinking"), "output_config": body.get("output_config"),
                   "keys": sorted(body.keys()), "n_tools": len(body.get("tools") or []),
                   "tool_names": [t.get("name") for t in body.get("tools") or []],
                   "n_messages": len(msgs), "system_len": len(sys_text), "system_start": sys_text[:300],
                   "last_role": msgs[-1].get("role") if msgs else None,
                   "last_text": text_of(msgs[-1].get("content"))[:60000] if msgs else None,
                   "metadata": body.get("metadata"),
                   "markers": {m: {"system": m in sys_text,
                                   "messages": [i for i, mm in enumerate(msgs) if m in json.dumps(mm)]} for m in MARKERS},
                   "first_message_start": json.dumps(msgs[0])[:400] if msgs else None}
            with open(log_path, "a") as f:
                f.write(json.dumps(rec) + "\n")
        if comp:
            blocks, stop, inp = [{"type": "text", "text": "<summary>The user asked to run echo hi. It printed hi.</summary>"}], "end_turn", 2000
        elif k <= TURNS:
            cmd = ({"command": COMMANDS[k - 1], "description": f"Replayed command {k}", "timeout": 300000}
                   if COMMANDS else {"command": f"echo hi {k}", "description": "Print hi"})
            blocks, stop, inp = [{"type": "tool_use", "id": f"toolu_fake{k}", "name": "Bash",
                                  "input": cmd}], "tool_use", (reported if k == TURNS else 12000 + 1000 * k)
        else:
            blocks, stop, inp = [{"type": "text", "text": "done"}], "end_turn", 3000
        if body.get("stream"):
            self.send_response(200); self.send_header("content-type", "text/event-stream"); self.end_headers()
            def ev(name, data):
                self.wfile.write(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode()); self.wfile.flush()
            ev("message_start", {"type": "message_start", "message": {"id": f"msg_fake{k}{int(comp)}", "type": "message", "role": "assistant",
                "model": body.get("model"), "content": [], "stop_reason": None, "stop_sequence": None,
                "usage": {"input_tokens": inp, "output_tokens": 1, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}}})
            for i, b in enumerate(blocks):
                if b["type"] == "text":
                    ev("content_block_start", {"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}})
                    ev("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": b["text"]}})
                else:
                    ev("content_block_start", {"type": "content_block_start", "index": i, "content_block": {"type": "tool_use", "id": b["id"], "name": b["name"], "input": {}}})
                    ev("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}})
                ev("content_block_stop", {"type": "content_block_stop", "index": i})
            ev("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                                 "usage": {"input_tokens": inp, "output_tokens": 20}})
            ev("message_stop", {"type": "message_stop"})
        else:
            self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps({"id": f"msg_fake{k}", "type": "message", "role": "assistant", "model": body.get("model"),
                "content": blocks, "stop_reason": stop, "stop_sequence": None,
                "usage": {"input_tokens": inp, "output_tokens": 20}}).encode())


ThreadingHTTPServer((os.environ.get("FAKE_HOST", "127.0.0.1"), port), H).serve_forever()   # 0.0.0.0 for task containers
