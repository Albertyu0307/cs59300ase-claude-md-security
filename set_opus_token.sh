#!/usr/bin/env bash
# Usage: set_opus_token.sh   Run inside the VM, in a terminal (not through Claude). Added 2026-12-10.
# Asks for a Claude subscription token without showing it and saves it to ~/lscb/opus.env (readable only by you),
# for claude_run_opus.sh. Make the token first with `claude setup-token` on a machine with a browser. The old file is
# kept as opus.env.old. The token is never printed or put on a command line. Then run ~/lscb/check_opus.sh.
umask 077
read -rsp "Paste the token from 'claude setup-token', then press Enter: " tok; echo
[ -n "$tok" ] || { echo "No token entered, nothing saved." >&2; exit 1; }
[ -f ~/lscb/opus.env ] && cp -p ~/lscb/opus.env ~/lscb/opus.env.old
printf 'export CLAUDE_CODE_OAUTH_TOKEN=%q\nexport CLAUDE_FORCE_OAUTH=1\n' "$tok" > ~/lscb/opus.env
chmod 600 ~/lscb/opus.env
unset tok
echo "Saved to ~/lscb/opus.env. Check it with ~/lscb/check_opus.sh."
