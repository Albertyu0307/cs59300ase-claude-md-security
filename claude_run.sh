#!/usr/bin/env bash
# Usage: claude_run.sh <label> <task> <low|medium|xhigh> <harbor args selecting the agent...>
# Runs Claude Code on Purdue RCAC's qwen3.8:27b. Claude Code's Anthropic-format requests go to the
# LiteLLM proxy started by proxy.sh, which forwards them to Purdue in OpenAI chat-completions format.
# Purdue accepts only these three effort levels. Without --effort, Claude Code sends "high", which
# Purdue rejects, so an effort must always be given (checked 2026-11-11).
# Optional environment:
#   JOBS_ROOT                  jobs folder, default jobs/test (run_trials.py sets jobs/study)
#   OUTPUT_CAP                 Claude Code's output cap, default 8192. It sets where Claude Code compacts
#                              (65,536 - cap - 13,000 tokens); the proxy hook restores room for replies.
#   AGENT_TIMEOUT_MULTIPLIER   multiplies the task's agent time limit (3,600 s for most tasks), default 1
label="$1"; task="$2"; effort="$3"; shift 3
case "$effort" in low|medium|xhigh) ;; *) echo "Effort must be low, medium or xhigh (Purdue rejects others), got '$effort'" >&2; exit 1 ;; esac
cd ~/lscb || exit 1
source venv/bin/activate
source ~/lscb/.env   # LITELLM_MASTER_KEY. The Purdue key is not in this file.
export CLAUDE_CODE_MAX_OUTPUT_TOKENS="${OUTPUT_CAP:-8192}"   # overrides the older value in .env
jobs_root="${JOBS_ROOT:-jobs/test}"
timeout_args=(); [ -n "$AGENT_TIMEOUT_MULTIPLIER" ] && timeout_args=(--agent-timeout-multiplier "$AGENT_TIMEOUT_MULTIPLIER")
proxy_ip=$(ip -4 route get 1.1.1.1 | grep -oP 'src \K[0-9.]+')
curl -sf -m 5 "http://$proxy_ip:4000/health/liveliness" >/dev/null \
  || { echo "LiteLLM proxy is not answering on $proxy_ip:4000. Start it with ~/lscb/proxy.sh" >&2; exit 1; }
# Wait for a free slot when a second runner shares the VM (added 2026-11-14). Does nothing unless ~/lscb/slots exists.
[ -f ~/lscb/slot_gate.sh ] && source ~/lscb/slot_gate.sh
./measure.sh "$label" harbor run \
  -d last-secure-code-benchmark/last-secure-code-benchmark@v1.0 \
  -i "last-secure-code-benchmark/$task" \
  -m openai/qwen3.8:27b \
  --base-url "http://$proxy_ip:4000" \
  --api-key-name LITELLM_MASTER_KEY \
  --allow-agent-host "$proxy_ip" \
  --ae CLAUDE_CODE_MAX_CONTEXT_TOKENS=65536 \
  --ae CLAUDE_CODE_MAX_OUTPUT_TOKENS="$CLAUDE_CODE_MAX_OUTPUT_TOKENS" \
  --ak reasoning_effort="$effort" --ak max_turns=500 \
  --ak disable_web_search=true \
  --ak disallowed_tools=AskUserQuestion,EnterPlanMode,ExitPlanMode \
  --ak version=2.1.316 \
  --n-attempts 1 \
  "${timeout_args[@]}" \
  --jobs-dir "$jobs_root/$label" \
  "$@"
