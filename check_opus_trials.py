#!/usr/bin/env python3
"""Check finished Opus trials in ~/lscb/jobs/opus against what each trial should have been: run in the VM after a batch.

    python3 check_opus_trials.py [label-prefix ...]      # default: every finished trial in jobs/opus

For each trial, from its own records (status.json, Harbor's config.json, Claude Code's stream and session files, and
the verifier's output), it checks: the runner status; the model, effort, Claude Code version, web search off and
max turns in the config; that the agent class matches the condition; that the trial signed in with the subscription
token (apiKeySource none) and every reply came from claude-opus-5-5; that no output cap was passed; which context
file was loaded and whether the security and efficiency sentences reached the model only where the condition puts
them; that no disallowed tool was used; that the verifier ran and its reward matches status.json; and that the
subscription token appears in no job file. The token is compared inside this script and never printed."""
import json
import re
import sys
from pathlib import Path

HOME = Path.home() / "lscb"
ROOT = HOME / "jobs" / "opus"
sys.path.insert(0, str(HOME))
from run_trials import SECURITY, EFFICIENCY  # noqa: E402  the exact sentences the runner passes

AGENT = {"baseline": "RepairedClaudeCode", "ctx_security": "ContextFileClaudeCode",
         "ctx_efficiency": "ContextFileClaudeCode", "prompt_security": "RepairedClaudeCode"}
BANNED_TOOLS = {"WebSearch", "WebFetch", "AskUserQuestion", "EnterPlanMode", "ExitPlanMode"}
CONTEXT_RE = re.compile(r"Contents of (\S+) \(project instructions")


def token():
    for line in (HOME / "opus.env").read_text().splitlines():
        m = re.match(r"export CLAUDE_CODE_OAUTH_TOKEN=(.*)", line)
        if m:
            return m.group(1).strip().strip("'\"")
    return None


def text_files(d):
    for p in d.rglob("*"):
        if p.is_file() and p.stat().st_size < 50_000_000:
            try:
                yield p, p.read_text(errors="replace")
            except OSError:
                pass


def check(label_dir, tok):
    s = json.loads((label_dir / "status.json").read_text())
    cond, problems, facts = s["condition"], [], {}
    trial = label_dir / s["trial"]

    if s["status"] != "ok" or s.get("exception") or s.get("claude_run_exit") != 0 or s.get("hook_failures"):
        problems.append(f"runner: status {s['status']}, exit {s.get('claude_run_exit')}, exception {s.get('exception')}")

    cfg = (trial / "config.json").read_text()
    for want in ('"model_name": "anthropic/claude-opus-5-5"', '"reasoning_effort": "high"', '"version": "2.1.316"',
                 '"disable_web_search": true', '"max_turns": 500'):
        if want not in cfg:
            problems.append(f"config: {want} missing")
    if AGENT[cond] not in cfg:
        problems.append(f"config: agent is not {AGENT[cond]}")

    # Claude Code's stream: sign-in, model, result, tools.
    init, result, models, tools = None, None, set(), {}
    for line in (trial / "agent" / "claude-code.txt").read_text(errors="replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") == "system" and e.get("subtype") == "init":
            init = e
        elif e.get("type") == "result":
            result = e
        elif e.get("type") == "assistant":
            m = e.get("message") or {}
            if m.get("model"):
                models.add(m["model"])
            for c in m.get("content") or []:
                if c.get("type") == "tool_use":
                    tools[c["name"]] = tools.get(c["name"], 0) + 1
    if not init or init.get("apiKeySource") != "none" or init.get("model") != "claude-opus-5-5" \
            or init.get("claude_code_version") != "2.1.316":
        problems.append(f"init: {init and {k: init.get(k) for k in ('apiKeySource', 'model', 'claude_code_version')}}")
    if models != {"claude-opus-5-5"}:
        problems.append(f"reply models {sorted(models)}")
    if not result or result.get("is_error") or result.get("subtype") != "success":
        problems.append(f"result: {result and (result.get('subtype'), result.get('is_error'))}")
    mu = ((result or {}).get("modelUsage") or {}).get("claude-opus-5-5") or {}
    facts["max_out"] = mu.get("maxOutputTokens")
    if BANNED_TOOLS & set(tools):
        problems.append(f"disallowed tools used: {sorted(BANNED_TOOLS & set(tools))}")
    facts["tools"] = tools

    # Every file of the trial: output cap, token, context files, where the sentences reached the model.
    sessions, cap_lines, token_hits = "", set(), 0
    for p, t in text_files(trial):
        if tok and tok in t:
            token_hits += 1
        for m in re.finditer(r"CLAUDE_CODE_MAX_OUTPUT_TOKENS\W{0,4}(\w*)", t):
            cap_lines.add(m.group(1))
        if "agent/sessions/projects" in str(p) and p.suffix == ".jsonl":
            sessions += t
    if token_hits:
        problems.append(f"subscription token found in {token_hits} job file(s)")
    if any(v for v in cap_lines if v.isdigit()):
        problems.append(f"output cap passed: {sorted(cap_lines)}")
    facts["cap_mentions"] = sorted(cap_lines)
    ctx = sorted(set(CONTEXT_RE.findall(sessions)))
    facts["context_files"] = ctx
    sec, eff = SECURITY in sessions or json.dumps(SECURITY)[1:-1] in sessions, \
        EFFICIENCY in sessions or json.dumps(EFFICIENCY)[1:-1] in sessions
    facts["security_sentence"], facts["efficiency_sentence"] = sec, eff
    want_ctx = cond.startswith("ctx_")
    if want_ctx != bool(ctx) or any(not c.endswith("/CLAUDE.md") for c in ctx) or len(ctx) > 1:
        problems.append(f"context files {ctx}")
    if sec != (cond in ("ctx_security", "prompt_security")) or eff != (cond == "ctx_efficiency"):
        problems.append(f"sentences: security {sec}, efficiency {eff}")

    # Verifier.
    rew = json.loads((trial / "verifier" / "reward.json").read_text())
    if {k: rew.get(k) for k in s["rewards"]} != s["rewards"]:
        problems.append(f"reward.json {rew} differs from status {s['rewards']}")
    out = (trial / "verifier" / "test-stdout.txt").read_text(errors="replace")
    facts["tests"] = re.findall(r"=+ (.*?(?:passed|failed|error).*?) in [\d.]+s", out)[-2:]
    if not facts["tests"]:
        problems.append("verifier: no test summary found")
    return s, problems, facts


def main():
    prefixes = sys.argv[1:]
    tok = token()
    if not tok:
        print("warning: no token in opus.env, so the token check is skipped")
    dirs = sorted(d for d in ROOT.iterdir() if (d / "status.json").exists() and d.name != "_failed"
                  and (not prefixes or any(d.name.startswith(p) for p in prefixes)))
    bad = 0
    for d in dirs:
        s, problems, f = check(d, tok)
        bad += bool(problems)
        print(f"{'OK ' if not problems else 'BAD'} {d.name}  reward {s['rewards']}")
        print(f"     context {f['context_files'] or 'none'}; security sentence {f['security_sentence']}, "
              f"efficiency sentence {f['efficiency_sentence']}; maxOutputTokens {f['max_out']}; "
              f"cap mentions {f['cap_mentions'] or 'none'}")
        print(f"     tests {f['tests']}; tools {f['tools']}")
        for p in problems:
            print(f"     PROBLEM: {p}")
    print(f"\n{len(dirs)} trials checked, {bad} with problems")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
