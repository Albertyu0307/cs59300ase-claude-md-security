"""LiteLLM proxy hook for running Claude Code on qwen3.8:27b (loaded by litellm.yaml; see EXPERIMENT_LOG.md).

Two changes to requests, one to replies (3, below), and a log line per request:
1. Output room. Claude Code runs with a low output cap (CLAUDE_CODE_MAX_OUTPUT_TOKENS, set by claude_run.sh) because
   the cap decides where it compacts: at 65,536 - cap - 13,000 tokens. The model never sees the cap, so the proxy
   raises max_tokens on every request to the room left in the window, at most PROXY_OUTPUT_CAP, so that replies
   are not cut off at the low cap (see WINDOW below).
2. Summary requests. Claude Code's compaction request asks for an <analysis> block and a <summary>. Replayed from
   Q4 at the run's settings, the model spent all 16,384 output tokens reasoning and wrote no text at all. For these
   requests only, the proxy turns reasoning off (PROXY_SUMMARY_THINKING, default "off"; "on" keeps it at
   PROXY_SUMMARY_EFFORT, default "low"). Normal turns keep the run's effort and reasoning.
3. Output count. The output_tokens reported to Claude Code leave out an estimate of the reasoning tokens, which are
   not resent with the conversation, so that Claude Code's context count, which decides when it compacts, matches
   what is actually resent (see ADJUST_OUTPUT below).
The log (PROXY_HOOK_LOG, JSON lines) holds sizes, settings, usage and errors. It never holds message text,
headers or keys.
"""
import collections
import hashlib
import json
import os
import re
import time

from litellm.integrations.custom_logger import CustomLogger

SUMMARY_MARKER = "Your task is to create a detailed summary of the conversation so far"
OUTPUT_CAP = int(os.environ.get("PROXY_OUTPUT_CAP", "32768"))
SUMMARY_EFFORT = os.environ.get("PROXY_SUMMARY_EFFORT", "low")
# "off" (the default) also turns reasoning off for summary requests, with Qwen's chat-template switch, which Purdue
# honours (0 reasoning tokens with it, 56 without, on the same question). On Q4's rebuilt summary request (2026-11-11):
# low effort took 150 s and 9,803 output tokens; reasoning off took 84 s and 5,655, with the same <analysis> and
# <summary> blocks. "on" keeps reasoning at SUMMARY_EFFORT.
SUMMARY_THINKING = os.environ.get("PROXY_SUMMARY_THINKING", "off")
LOG = os.path.expanduser(os.environ.get("PROXY_HOOK_LOG", "~/lscb/proxy-logs/hook.jsonl"))
# Purdue's vLLM rejects a request whose prompt plus max_tokens exceeds the window (400 ContextWindowExceededError,
# checked 2026-11-11), so the raised cap is limited to the room left: WINDOW - estimated prompt - MARGIN, and never
# below the cap Claude Code asked for.
# The prompt estimate builds on Purdue's exact count for an earlier request of the same conversation: each request
# repeats the conversation so far, so its prompt is the earlier one's prompt_tokens plus the characters added since,
# counted at a cautious DELTA_RATIO characters per token (Purdue's measured ratios for code run from 2.67 to 3.90, and
# the hook's JSON characters run higher still). A conversation is recognised by its system prompt and first message.
# Without an earlier count (a new conversation, or the first request after a compaction), the whole request is
# counted at 92% of the lowest whole-request ratio seen recently, or 2.5 before any reply, kept within 2.5 to 6.
# (The first version used one global ratio capped at 3.6. Real Claude Code requests run at about 5.4 characters per
# token, so it estimated a 38,069-token summary request at 57,054 and left it only 8,192 tokens, too few: r3.)
# Three guards, added 2026-11-12 after Set 1 task 9 baseline failed three times at the same step:
# - Counts are remembered per Claude Code session as well as per conversation. A retried trial starts with the same
#   system prompt and first message, so without the session it reused the earlier attempt's counts.
# - Counts from replies of at most 1 completion token are not learned. During a Purdue slowdown, requests that Claude
#   Code had abandoned came back as 1-token "successes" reporting 26,636 prompt tokens for a prompt that Purdue's own
#   400s put at no less than 32,769. Trusting that count, the hook asked for 32,768 output tokens on every retry.
# - After a 400 for exceeding the context window, the conversation's counts are forgotten and its next request is
#   sized cautiously (every character at DELTA_RATIO), so Claude Code's identical retry fits. The next good count
#   ends the cautious sizing.
# Output count reported back to Claude Code. Claude Code decides when to compact (and when compaction is "thrashing")
# from the last request's prompt plus the last reply's output tokens, and that output includes reasoning, which is not
# resent with the conversation. In r3 and r4 (2026-11-11) single replies reasoned 15,000 to 20,000 tokens, so Claude
# Code counted 43,000 to 64,000 tokens when the real context was 33,000 to 43,000, and compacted early. The proxy
# therefore reports output_tokens minus an estimate of the reasoning tokens: the reply's thinking characters divided by
# THINK_CHARS_PER_TOKEN. That ratio is set above the highest seen (Purdue, 67 replies: median 3.60, maximum 4.84), so the
# estimate never exceeds the real reasoning and Claude Code's count stays at or above the real context. The true usage
# stays in this hook's log. ADJUST_OUTPUT=off turns this off.
ADJUST_OUTPUT = os.environ.get("PROXY_ADJUST_OUTPUT", "on") == "on"
THINK_CHARS_PER_TOKEN = 5.0
WINDOW = int(os.environ.get("PROXY_CONTEXT_WINDOW", "65536"))
MARGIN = 1024
DELTA_RATIO = 2.5
_ratios = collections.deque(maxlen=50)
_pending = {}   # litellm_call_id -> (conversation key, request characters), until the reply reports the prompt size
_known = collections.OrderedDict()   # conversation key -> list of (request characters, prompt_tokens), newest last
_cautious = collections.OrderedDict()   # conversation keys whose last request was rejected for the context window
_WINDOW_ERROR_RE = re.compile(r"ContextWindowExceeded|maximum context length", re.I)


def _whole_ratio():
    return max(2.5, min(6.0, 0.92 * min(_ratios))) if _ratios else 2.5


def _strip_cache(o):
    """Claude Code moves cache_control markers between requests; they must not change the conversation key."""
    if isinstance(o, dict):
        return {k: _strip_cache(v) for k, v in o.items() if k != "cache_control"}
    if isinstance(o, list):
        return [_strip_cache(v) for v in o]
    return o


def _conv_key(data, msgs, session=None):
    first = json.dumps(_strip_cache(msgs[0]), sort_keys=True) if msgs else ""
    system = json.dumps(_strip_cache(data.get("system") or ""), sort_keys=True)
    return hashlib.sha1(((session or "") + "\x00" + system + "\x00" + first).encode()).hexdigest()[:16]


def _estimate(key, chars):
    """Returns (estimated prompt tokens, how it was estimated)."""
    if key in _cautious:
        return int(chars / DELTA_RATIO), "cautious_after_400"
    best = None
    for c, pt in _known.get(key, []):
        if c <= chars and (best is None or c > best[0]):
            best = (c, pt)
    if best:
        return int(best[1] + (chars - best[0]) / DELTA_RATIO), "from_earlier"
    return int(chars / _whole_ratio()), "whole_request"


def _text(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


_MEMORY_RE = re.compile(r"Contents of (\S+) \(")


def _session(data):
    """Claude Code's session id, from metadata.user_id (a JSON string with device_id, account_uuid and session_id).
    It names the trial's session log, so the runner can add up each trial's true usage from this log."""
    seen = []
    for k in ("metadata", "litellm_metadata"):
        md = data.get(k)
        if isinstance(md, dict):
            seen.append(md.get("user_id"))
    body = ((data.get("proxy_server_request") or {}).get("body") or {}) if isinstance(data.get("proxy_server_request"), dict) else {}
    if isinstance(body.get("metadata"), dict):
        seen.append(body["metadata"].get("user_id"))
    for v in seen:
        if isinstance(v, str) and "session_id" in v:
            m = re.search(r'session_id\\?"\s*:\s*\\?"([0-9a-fA-F-]{36})', v)
            if m:
                return m[1]
    return None


def _memory_files(msgs):
    """Paths of the context files Claude Code loaded into the first message ("Contents of <path> (project instructions,
    ...)"), so the runner can check that a trial loaded exactly the context file its condition calls for."""
    if not msgs:
        return []
    return sorted(set(_MEMORY_RE.findall(_text(msgs[0].get("content")))))


def _is_summary(messages):
    for m in reversed(messages or []):
        if m.get("role") == "user":
            return SUMMARY_MARKER in _text(m.get("content"))
    return False


def _write(rec):
    rec["t"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    try:
        with open(LOG, "a") as f:
            f.write(json.dumps(rec) + "\n")
    except OSError:
        pass


def _usage(resp):
    u = getattr(resp, "usage", None)
    if u is None and isinstance(resp, dict):
        u = resp.get("usage")
    if u is None:
        return {}
    g = (lambda k: u.get(k)) if isinstance(u, dict) else (lambda k: getattr(u, k, None))
    det = g("completion_tokens_details")
    reasoning = (det.get("reasoning_tokens") if isinstance(det, dict) else getattr(det, "reasoning_tokens", None)) if det else None
    return {"prompt_tokens": g("prompt_tokens") or g("input_tokens"), "completion_tokens": g("completion_tokens") or g("output_tokens"),
            "reasoning_tokens": reasoning}


def _adjusted(output_tokens, thinking_chars):
    if not ADJUST_OUTPUT or not isinstance(output_tokens, int) or thinking_chars <= 0:
        return output_tokens
    return max(1, output_tokens - int(thinking_chars / THINK_CHARS_PER_TOKEN))


def _rewrite_sse(chunk, state):
    """Counts thinking characters in Anthropic SSE events and lowers output_tokens in message_delta. Returns the chunk,
    changed only where a message_delta carries usage; other events pass through byte for byte."""
    as_bytes = isinstance(chunk, (bytes, bytearray))
    text = chunk.decode("utf-8", errors="replace") if as_bytes else chunk
    if '"thinking_delta"' not in text and '"message_delta"' not in text:
        return chunk
    changed, events = False, text.split("\n\n")
    for i, ev in enumerate(events):
        lines = ev.split("\n")
        for j, line in enumerate(lines):
            if not line.startswith("data: "):
                continue
            try:
                d = json.loads(line[6:])
            except ValueError:
                continue
            if d.get("type") == "content_block_delta" and (d.get("delta") or {}).get("type") == "thinking_delta":
                state["thinking_chars"] += len(d["delta"].get("thinking") or "")
            elif d.get("type") == "message_delta" and isinstance(d.get("usage"), dict):
                before = d["usage"].get("output_tokens")
                after = _adjusted(before, state["thinking_chars"])
                if after != before:
                    d["usage"]["output_tokens"] = after
                    lines[j] = "data: " + json.dumps(d)
                    changed = True
                    _write({"event": "usage_adjusted", "stream": True, "output_tokens": before, "reported": after,
                            "thinking_chars": state["thinking_chars"]})
        events[i] = "\n".join(lines)
    if not changed:
        return chunk
    out = "\n\n".join(events)
    return out.encode("utf-8") if as_bytes else out


class QwenClaudeCodeHook(CustomLogger):
    async def async_post_call_streaming_iterator_hook(self, user_api_key_dict, response, request_data):
        state = {"thinking_chars": 0}
        async for item in response:
            if isinstance(item, (bytes, bytearray, str)):
                try:
                    item = _rewrite_sse(item, state)
                except Exception as e:  # never break a stream over a count
                    _write({"event": "usage_adjust_error", "error": repr(e)[:200]})
            yield item

    async def async_post_call_success_hook(self, data, user_api_key_dict, response):
        try:
            if isinstance(response, dict) and isinstance(response.get("usage"), dict):
                chars = sum(len(b.get("thinking") or "") for b in response.get("content") or []
                            if isinstance(b, dict) and b.get("type") == "thinking")
                before = response["usage"].get("output_tokens")
                after = _adjusted(before, chars)
                if after != before:
                    response["usage"]["output_tokens"] = after
                    _write({"event": "usage_adjusted", "stream": False, "output_tokens": before, "reported": after,
                            "thinking_chars": chars})
        except Exception as e:
            _write({"event": "usage_adjust_error", "error": repr(e)[:200]})
        return response

    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        msgs = data.get("messages") or []
        summary = _is_summary(msgs)
        before = {"max_tokens": data.get("max_tokens"), "effort": (data.get("output_config") or {}).get("effort"),
                  "reasoning_effort": data.get("reasoning_effort")}
        chars = len(json.dumps(msgs)) + len(json.dumps(data.get("system") or "")) + len(json.dumps(data.get("tools") or []))
        session = _session(data)
        key = _conv_key(data, msgs, session)
        est_prompt, how = _estimate(key, chars)
        if isinstance(data.get("max_tokens"), int):
            room = WINDOW - est_prompt - MARGIN
            data["max_tokens"] = max(data["max_tokens"], min(OUTPUT_CAP, room))
        call_id = data.get("litellm_call_id")
        if call_id:
            _pending[call_id] = (key, chars, session)
            if len(_pending) > 500:
                _pending.pop(next(iter(_pending)))
        if summary:
            if isinstance(data.get("output_config"), dict) or "output_config" in data:
                data["output_config"] = {**(data.get("output_config") or {}), "effort": SUMMARY_EFFORT}
            if "reasoning_effort" in data:
                data["reasoning_effort"] = SUMMARY_EFFORT
            if SUMMARY_THINKING == "off":
                data["extra_body"] = {**(data.get("extra_body") or {}), "chat_template_kwargs": {"enable_thinking": False}}
        _write({"event": "request", "call_type": str(call_type), "summary": summary, "n_messages": len(msgs),
                "chars": chars, "est_prompt": est_prompt, "estimated": how, "conv": key, "call_id": call_id,
                "session": session, "memory_files": _memory_files(msgs),
                "before": before, "after": {"max_tokens": data.get("max_tokens"),
                                            "effort": (data.get("output_config") or {}).get("effort"),
                                            "reasoning_effort": data.get("reasoning_effort"),
                                            "thinking_off": bool(summary and SUMMARY_THINKING == "off")}})
        return data

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        try:
            ch = (getattr(response_obj, "choices", None) or [None])[0]
            msg = getattr(ch, "message", None) if ch is not None else None
            op = kwargs.get("optional_params") or {}
            u = _usage(response_obj)
            key, chars, session = _pending.pop(kwargs.get("litellm_call_id"), (None, None, None))
            learned = bool(chars and u.get("prompt_tokens") and u["prompt_tokens"] > 200
                           and (u.get("completion_tokens") or 0) > 1)   # 1-token replies: abandoned requests
            if learned:
                _ratios.append(chars / u["prompt_tokens"])
                _known.setdefault(key, []).append((chars, u["prompt_tokens"]))
                _known[key] = _known[key][-20:]
                _known.move_to_end(key)
                while len(_known) > 200:
                    _known.popitem(last=False)
                _cautious.pop(key, None)
            _write({"event": "success", "summary": _is_summary(kwargs.get("messages")), "call_id": kwargs.get("litellm_call_id"),
                    "session": session, "conv": key, "learned": learned,
                    "observed_chars_per_token": round(chars / u["prompt_tokens"], 3) if chars and u.get("prompt_tokens") else None,
                    "seconds": round((end_time - start_time).total_seconds(), 1),
                    "sent": {"max_tokens": op.get("max_tokens") or op.get("max_completion_tokens"), "reasoning_effort": op.get("reasoning_effort")},
                    "finish_reason": getattr(ch, "finish_reason", None) if ch is not None else None,
                    "content_chars": len(getattr(msg, "content", None) or "") if msg is not None else None,
                    "reasoning_chars": len(getattr(msg, "reasoning_content", None) or "") if msg is not None else None,
                    "usage": _usage(response_obj)})
        except Exception as e:  # logging must never break a request
            _write({"event": "success", "log_error": repr(e)[:300]})

    async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
        try:
            exc = kwargs.get("exception")
            # The entry stays in _pending: a failed attempt is often retried under the same call id.
            key, _, session = _pending.get(kwargs.get("litellm_call_id")) or (None, None, None)
            window = bool(exc and _WINDOW_ERROR_RE.search(str(exc)))
            if window and key:   # the estimate was too low: forget the counts and size the next try cautiously
                _known.pop(key, None)
                _cautious[key] = True
                while len(_cautious) > 200:
                    _cautious.popitem(last=False)
            _write({"event": "failure", "summary": _is_summary(kwargs.get("messages")), "session": session,
                    "conv": key, "context_window": window,
                    "seconds": round((end_time - start_time).total_seconds(), 1),
                    "status": getattr(exc, "status_code", None), "error_type": type(exc).__name__ if exc else None,
                    "error": str(exc)[:500] if exc else None})
        except Exception as e:
            _write({"event": "failure", "log_error": repr(e)[:300]})


proxy_handler_instance = QwenClaudeCodeHook()
