#!/bin/sh
set -eu
trap 'rm -f summary-output.tmp' EXIT HUP INT TERM
printf '  job\tOK\nnext  ' | ./heartbeat-summary 64 > summary-output.tmp
printf 'chars=11 words=3\njob OK next\n' | cmp - summary-output.tmp
printf 'PASS counts and normalized whitespace\n'
awk 'BEGIN { for (i=0;i<100;i++) printf "word " }' | ./heartbeat-summary 80 > summary-output.tmp
[ "$(wc -c < summary-output.tmp)" -le 80 ]
grep -q '^chars=499 words=100$' summary-output.tmp
grep -q '\[truncated\]$' summary-output.tmp
printf 'PASS hard output limit and original normalized counts\n'
printf '' | ./heartbeat-summary 64 > summary-output.tmp
printf 'chars=0 words=0\n\n' | cmp - summary-output.tmp
printf 'PASS empty\n'
rc=0; printf 'bad\033thing' | ./heartbeat-summary 64 > summary-output.tmp 2>/dev/null || rc=$?
[ "$rc" -eq 2 ]; [ ! -s summary-output.tmp ]
printf 'PASS untrusted control characters rejected\n'
rc=0; printf 'ok' | ./heartbeat-summary 63 > summary-output.tmp 2>/dev/null || rc=$?
[ "$rc" -eq 2 ]; [ ! -s summary-output.tmp ]
printf 'PASS invalid limit\n'
