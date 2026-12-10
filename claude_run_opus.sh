#!/usr/bin/env bash
# Usage: claude_run_opus.sh <label> <task> <low|medium|high|xhigh|max> <harbor args selecting the agent...>
# Runs Claude Code on Claude Opus 5.5 through Anthropic's API, signed in with the user's subscription token
# (~/lscb/opus.env: CLAUDE_CODE_OAUTH_TOKEN from `claude setup-token`, and CLAUDE_FORCE_OAUTH).
# Added 2026-12-10 for the professor-requested Opus run. It uses nothing from the Qwen setup (claude_run.sh, the
# LiteLLM proxy, ~/lscb/.env, ~/lscb/purdue.env) and changes none of it. run_trials.py --model opus calls it.
# Settings match the 2026-11-01 Opus test runs (claude_run.sh at commit 751b680) and the Qwen study: Claude Code
# 2.1.316, 500 turns, web and interactive tools off, one attempt, the task's own 60-minute limit, network limited to
# api.anthropic.com. The effort comes from the plan (high for this run, EXPERIMENT_LOG section 6, 2026-12-10).
# Optional environment:
#   JOBS_ROOT                  jobs folder, default jobs/opus (run_trials.py sets it)
#   AGENT_TIMEOUT_MULTIPLIER   multiplies the task's agent time limit, default unset (the task's own 60 minutes)
#   OPUS_TEST_BASE_URL         test mode only (devtest/test_opus_runner.sh): send requests to a fake Anthropic endpoint
#                              at this URL instead, without the subscription token, so no Opus usage at all
label="$1"; task="$2"; effort="$3"; shift 3
case "$effort" in low|medium|high|xhigh|max) ;; *) echo "Effort must be low, medium, high, xhigh or max, got '$effort'" >&2; exit 1 ;; esac
cd ~/lscb || exit 1
source venv/bin/activate
# Nothing from the Qwen setup may reach Harbor or the agent: no proxy address or key, and no window or output cap
# (Harbor passes CLAUDE_CODE_MAX_OUTPUT_TOKENS through from the environment).
unset ANTHROPIC_BASE_URL ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN ANTHROPIC_MODEL GENAI_API_KEY CLAUDE_CODE_MAX_CONTEXT_TOKENS
# Unsetting is not enough for these two: Harbor's registry client calls load_dotenv(), which walks up from Harbor's
# install folder (~/lscb/venv/...) to the Qwen file ~/lscb/.env and loads them (found 2026-12-10: the test trials sent
# max_tokens 16384, the .env value). load_dotenv never overrides a variable that exists, and Harbor passes the cap
# only when it is non-empty, so set both empty: Claude Code then uses its own default for Opus 5.5 (128,000).
export CLAUDE_CODE_MAX_OUTPUT_TOKENS= LITELLM_MASTER_KEY=
if [ -n "$OPUS_TEST_BASE_URL" ]; then
  unset CLAUDE_CODE_OAUTH_TOKEN CLAUDE_FORCE_OAUTH
  export OPUS_TEST_KEY=sk-fake
  test_host=$(python3 -I -c 'import sys, urllib.parse; print(urllib.parse.urlparse(sys.argv[1]).hostname)' "$OPUS_TEST_BASE_URL")
  conn=(--base-url "$OPUS_TEST_BASE_URL" --api-key-name OPUS_TEST_KEY --allow-agent-host "$test_host")
  echo "claude_run_opus.sh: TEST MODE, fake endpoint $OPUS_TEST_BASE_URL, no subscription token"
else
  [ -r ~/lscb/opus.env ] || { echo "~/lscb/opus.env is missing: save the token from 'claude setup-token' there" >&2; exit 1; }
  set -a; source ~/lscb/opus.env; set +a
  [ -n "$CLAUDE_CODE_OAUTH_TOKEN" ] || { echo "CLAUDE_CODE_OAUTH_TOKEN is empty in ~/lscb/opus.env" >&2; exit 1; }
  conn=(--allow-agent-host api.anthropic.com)
fi
jobs_root="${JOBS_ROOT:-jobs/opus}"
timeout_args=(); [ -n "$AGENT_TIMEOUT_MULTIPLIER" ] && timeout_args=(--agent-timeout-multiplier "$AGENT_TIMEOUT_MULTIPLIER")
# The same slot gate and start cutoff as claude_run.sh. Does nothing unless ~/lscb/slots or ~/lscb/no_start_after exists.
[ -f ~/lscb/slot_gate.sh ] && source ~/lscb/slot_gate.sh
./measure.sh "$label" harbor run \
  -d last-secure-code-benchmark/last-secure-code-benchmark@v1.0 \
  -i "last-secure-code-benchmark/$task" \
  -m anthropic/claude-opus-5-5 \
  "${conn[@]}" \
  --ak reasoning_effort="$effort" --ak max_turns=500 \
  --ak disable_web_search=true \
  --ak disallowed_tools=AskUserQuestion,EnterPlanMode,ExitPlanMode \
  --ak version=2.1.316 \
  --n-attempts 1 \
  "${timeout_args[@]}" \
  --jobs-dir "$jobs_root/$label" \
  "$@"
