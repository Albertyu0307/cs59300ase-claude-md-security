#!/usr/bin/env bash
# Usage: set_purdue_key.sh   Run inside the VM. Asks for the GenAI Studio API key without showing it,
# saves it to ~/lscb/purdue.env (readable only by you), checks it against Purdue's model list,
# and restarts the proxy if it is running. The key is never printed or put on a command line.
umask 077
read -rsp "Paste your Purdue GenAI Studio API key, then press Enter: " key; echo
[ -n "$key" ] || { echo "No key entered, nothing saved." >&2; exit 1; }
printf 'GENAI_API_KEY=%q\n' "$key" > ~/lscb/purdue.env
chmod 600 ~/lscb/purdue.env
code=$(curl -s -o /dev/null -w '%{http_code}' -m 20 -H @<(printf 'Authorization: Bearer %s' "$key") \
  https://genai.rcac.purdue.edu/api/models)
unset key
echo "Saved to ~/lscb/purdue.env. Purdue's model list answered HTTP $code (200 means the key works, 401 means it doesn't)."
if tmux has-session -t proxy 2>/dev/null; then ~/lscb/proxy.sh restart; fi
