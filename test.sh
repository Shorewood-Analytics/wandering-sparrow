#!/bin/sh
set -eu
# Each fixture spans [1000, 2800], with a maximum gap of 720 seconds.
run() {
    expected=$1; label=$2; input=$3; shift 3
    rc=0
    printf '%b' "$input" | ./heartbeat-check "$@" > test-output.tmp 2>&1 || rc=$?
    if [ "$rc" -ne "$expected" ]; then
        printf 'FAIL %s expected %s got %s\n' "$label" "$expected" "$rc"; cat test-output.tmp; exit 1
    fi
    printf 'PASS %s\n' "$label"
}
trap 'rm -f test-output.tmp' EXIT HUP INT TERM
run 0 regular '2800\n2200\n1600\n1000\n' 720 1800 2800
run 1 internal-gap '2800\n1600\n1000\n' 720 1800 2800
grep -q 'GAP older=1600 newer=2800 seconds=1200' test-output.tmp
run 1 stale '1900\n1300\n' 720 1800 2800
run 1 empty '' 720 1800 2800
run 1 missing-window-start '2800\n2200\n' 720 1800 2800
run 2 future '2801\n' 720 1800 2800
run 2 duplicate '2800\n2800\n' 720 1800 2800
run 2 out-of-order '2200\n2300\n' 720 1800 2800
run 2 malformed 'two\n' 720 1800 2800
run 2 negative '-42\n' 720 1800 2800
run 2 unterminated '2800' 720 1800 2800
run 2 bad-window '2800\n' 0 1800 2800
run 1 empty-single-interval '' 600 600 2800
if [ -e /dev/full ]; then
    rc=0
    printf '2800\n2200\n1600\n1000\n' | ./heartbeat-check 720 1800 2800 >/dev/full || rc=$?
    [ "$rc" -eq 2 ] || exit 1
    echo 'PASS heartbeat output failure'
fi
# Malformed later input must never publish an apparently valid partial report.
for input in '2800\n1600\nmalformed\n' '2800\n2200\n1600\n1000\n900\nmalformed\n' '2800\n2200\n1600\n1000\n900\n900\n' '2800\n2200\n1600\n1000\n900\n901\n' '2800\n1600\n900\n800' '2800\n1600\n900\n8\0000\n'; do
    rc=0
    printf '%b' "$input" | ./heartbeat-check 720 1800 2800 >test-output.tmp 2>/dev/null || rc=$?
    [ "$rc" -eq 2 ] && [ ! -s test-output.tmp ] || exit 1
done
echo 'PASS malformed trailing history cannot publish partial gaps or success'
run 0 valid-old-tail '2800\n2200\n1600\n1000\n900\n800\n' 720 1800 2800
grep -q 'OK heartbeats=4 gaps=0' test-output.tmp
rc=0
seq 8192 -1 4096 | ./heartbeat-check 720 1800 8192 >test-output.tmp 2>/dev/null || rc=$?
[ "$rc" -eq 2 ] && [ ! -s test-output.tmp ] || exit 1
echo 'PASS 4096-row history limit fails closed even beyond window'
