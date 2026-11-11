#!/usr/bin/env bash
# Usage: proxy.sh [restart]   Starts the LiteLLM proxy in a tmux session named "proxy", on port 4000.
# Logs go to ~/lscb/proxy-logs/. The Purdue key is read from ~/lscb/purdue.env here and nowhere else,
# so it never reaches Harbor or the agent containers, which only get the local LITELLM_MASTER_KEY.
cd ~/lscb || exit 1
if tmux has-session -t proxy 2>/dev/null; then
  [ "$1" = restart ] || { echo "Proxy already running (tmux session 'proxy'). Use: proxy.sh restart"; exit 0; }
  tmux kill-session -t proxy
fi
[ -r purdue.env ] || echo "Warning: no ~/lscb/purdue.env, so requests to Purdue will fail until you run ~/lscb/set_purdue_key.sh" >&2
mkdir -p proxy-logs
log=~/lscb/proxy-logs/litellm-$(date +%Y%m%d-%H%M%S).log
tmux new-session -d -s proxy \
  "set -a; [ -r ~/lscb/purdue.env ] && . ~/lscb/purdue.env; . ~/lscb/.env; set +a; ~/lscb/proxy-venv/bin/litellm --config ~/lscb/litellm.yaml --host 0.0.0.0 --port 4000 2>&1 | tee -a $log"
for i in $(seq 60); do
  curl -sf -m 2 http://127.0.0.1:4000/health/liveliness >/dev/null && { echo "Proxy up on port 4000. Log: $log"; exit 0; }
  sleep 1
done
echo "Proxy did not come up within 60 s. See $log or: tmux attach -t proxy" >&2
exit 1
