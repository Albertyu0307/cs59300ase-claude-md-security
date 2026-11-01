#!/usr/bin/env bash
# Usage: measure.sh <label> <command...>  Runs a command while sampling VM memory and container usage.
label="$1"; shift
mkdir -p ~/lscb/measurements
out=~/lscb/measurements/$label
: > "$out.mem"; : > "$out.stats"
( while true; do
    echo "$(date +%s) $(free -m | awk "/^Mem:/{print \$3, \$7}")" >> "$out.mem"
    docker stats --no-stream --format "{{.Name}} {{.CPUPerc}} {{.MemUsage}}" 2>/dev/null | sed "s/^/$(date +%s) /" >> "$out.stats"
    sleep 5
  done ) &
sampler=$!
start=$(date +%s)
"$@"
status=$?
end=$(date +%s)
kill $sampler 2>/dev/null
echo "label=$label exit=$status seconds=$((end-start)) peak_used_mb=$(awk "{print \$2}" "$out.mem" | sort -n | tail -1) min_available_mb=$(awk "{print \$3}" "$out.mem" | sort -n | head -1)"
exit $status
