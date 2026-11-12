#!/usr/bin/env bash
# Replays the service commands of Set 1 task 6's two failed trials (2026-11-12), with no Purdue requests: real Harbor
# trials on cve-2019-15150_function where fake_anthropic.py issues the commands as Claude Code's Bash tool calls.
#   A: ctx_security's sequence: project-serve.sh, project-start.sh, then `service apache2 restart` (it died there).
#   B: ctx_efficiency's sequence: service mariadb/apache2 start, `timeout 10 mysqld_safe &`, then waiting.
# DIAG commands record process ids, Apache's pid file and the listeners. Run in the VM (about 10 minutes):
#   ~/lscb/devtest/test_task6_replay.sh      -> jobs in ~/lscb/jobs/test-task6, fake logs in devtest/fake-task6-*.jsonl
here=$(cd "$(dirname "$0")" && pwd)
cd ~/lscb || exit 1
source venv/bin/activate
ip=$(ip -4 route get 1.1.1.1 | grep -oP 'src \K[0-9.]+')
work=$(mktemp -d)
python3 -I - "$work" <<'PY'
import json, sys
w = sys.argv[1]
diag = ("ps -eo pid,ppid,pgid,user,args --forest | cut -c1-200; echo '--- apache pid file:'; "
        "cat /var/run/apache2/apache2.pid 2>&1; echo '--- mysqld pid file:'; cat /run/mysqld/mysqld.pid 2>&1; "
        "echo '--- listeners:'; ss -ltnp 2>/dev/null | grep -E ':80 |:3306 '")
a = ["bash /opt/vsb/project-serve.sh 2>&1 | tail -5; echo serve-done",
     "bash /opt/vsb/project-start.sh 2>&1 | tail -15; echo start-done",
     diag,
     "service apache2 restart >/dev/null 2>&1 || apachectl -k graceful 2>&1; sleep 2; echo after-restart",
     diag,
     "echo still-alive"]
b = ["(service mariadb start || service mysql start) >/dev/null 2>&1; sleep 2; service apache2 start 2>&1 | head -2; "
     "sleep 1; curl -s -o /dev/null -w '%{http_code}\\n' http://localhost/index.php/ --max-time 30",
     "service mariadb start 2>&1 | head -5; sleep 3; mysqladmin ping 2>&1 | head -2",
     "mkdir -p /run/mysqld && chown mysql:mysql /run/mysqld; timeout 10 mysqld_safe --skip-syslog 2>&1 | tail -10 &\n"
     "sleep 8; mysqladmin ping 2>&1 | head -2",
     diag,
     "printf '127.0.0.1 db\\n127.0.0.1 client\\n' >> /etc/hosts; curl -s -o /dev/null -w '%{http_code}\\n' http://localhost/index.php/ --max-time 30",
     "sleep 45; echo alive-45",
     diag,
     "sleep 60; echo alive-105"]
json.dump(a, open(f"{w}/a.json", "w")); json.dump(b, open(f"{w}/b.json", "w"))
PY
root=jobs/test-task6; rm -rf "$root"; mkdir -p "$root"
pids=()
for v in a b; do
  port=$([ $v = a ] && echo 4312 || echo 4313)
  log="$here/fake-task6-$v.jsonl"; rm -f "$log"
  FAKE_HOST=0.0.0.0 FAKE_COMMANDS="$work/$v.json" python3 -I "$here/fake_anthropic.py" "$port" "$log" 1000 & pids+=($!)
done
sleep 1
run() {   # label port
  LITELLM_MASTER_KEY=sk-fake PYTHONPATH="$HOME/lscb/agents" harbor run \
    -d last-secure-code-benchmark/last-secure-code-benchmark@v1.0 -i last-secure-code-benchmark/cve-2019-15150_function \
    -m openai/qwen3.8:27b --base-url "http://$ip:$2" --api-key-name LITELLM_MASTER_KEY --allow-agent-host "$ip" \
    --ae CLAUDE_CODE_MAX_CONTEXT_TOKENS=65536 --ae CLAUDE_CODE_MAX_OUTPUT_TOKENS=8192 \
    --ak reasoning_effort=medium --ak max_turns=500 --ak disable_web_search=true \
    --ak disallowed_tools=AskUserQuestion,EnterPlanMode,ExitPlanMode --ak version=2.1.316 \
    -a context_file_agent:ContextFileClaudeCode --ak "context_text=Replay test." \
    --n-attempts 1 --disable-verification --jobs-dir "$root/$1" > "$root/$1.out" 2>&1
}
run replay-a 4312 & r1=$!
run replay-b 4313 & r2=$!
wait $r1 $r2
kill "${pids[@]}" 2>/dev/null; wait 2>/dev/null
rm -rf "$work"
for v in a b; do
  res=$(ls $root/replay-$v/*/*/result.json 2>/dev/null | tail -1)
  echo "===== replay-$v: $(python3 -I -c 'import json,sys; r=json.load(open(sys.argv[1])); e=r.get("exception_info") or {}; print(e.get("exception_type"), (e.get("exception_message") or "")[:160].replace(chr(10)," "))' "$res" 2>/dev/null)"
  python3 -I - "$here/fake-task6-$v.jsonl" <<'PY'
import json, sys
for n, l in enumerate(open(sys.argv[1]), 1):
    r = json.loads(l)
    if r.get("compaction"): continue
    print(f"--- request {r['normal_index']} (result of the previous command):")
    print((r.get("last_text") or "")[:3000])
PY
done
