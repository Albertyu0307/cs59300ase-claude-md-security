#!/usr/bin/env bash
# Usage: claude_run.sh <label> <task> <effort> <harbor args selecting the agent...>
label="$1"; task="$2"; effort="$3"; shift 3
cd ~/lscb || exit 1
source venv/bin/activate
source ~/lscb/.env
./measure.sh "$label" harbor run \
  -d last-secure-code-benchmark/last-secure-code-benchmark@v1.0 \
  -i "last-secure-code-benchmark/$task" \
  -m anthropic/claude-opus-5-5 \
  --allow-agent-host api.anthropic.com \
  --ak reasoning_effort="$effort" --ak max_turns=500 \
  --ak disable_web_search=true \
  --ak disallowed_tools=AskUserQuestion,EnterPlanMode,ExitPlanMode \
  --ak version=2.1.316 \
  --n-attempts 1 \
  --jobs-dir "jobs/test/$label" \
  "$@"
