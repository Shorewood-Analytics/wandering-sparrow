#!/bin/sh
# Read-only local output. No command arguments, env values, network requests, or upload.
set -eu
[ "$#" -eq 0 ] || { echo "usage: wsp pi-audit" >&2; exit 2; }
echo "=== Architecture ==="; uname -sm
echo "=== Memory (KiB) ==="; grep -E '^(MemTotal|MemAvailable|SwapTotal|SwapFree|Dirty|Writeback):' /proc/meminfo
echo "=== CPU and load ==="; getconf _NPROCESSORS_ONLN; cat /proc/loadavg
echo "=== Root storage ==="; df -Pk /
echo "=== Largest resident processes (KiB; CPU is lifetime average) ==="
ps -eo pid,comm,pcpu,rss --sort=-rss | head -n 16
echo "=== 5-second activity: CPU, swap, I/O ==="
if command -v vmstat >/dev/null 2>&1; then vmstat 1 6; else echo "vmstat unavailable"; fi
