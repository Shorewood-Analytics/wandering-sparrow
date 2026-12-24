#!/bin/sh
set -eu
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
p="$tmp/prefix with space"; c="$tmp/config"
sh install/install.sh "$p" "$c" >/dev/null
[ -x "$p/bin/wsp" ] && [ -f "$c/wandering-sparrow/rules.json" ]
printf 'PASS installed relocated user-local release\n'
printf '2800\n2200\n1600\n1000\n' | "$p/bin/wsp" heartbeat-check 720 1800 2800 | grep -q 'OK heartbeats=4 gaps=0'
echo 'PASS installed C tool runs through launcher'
printf '{"rules":{"healthcare":[],"priority":[]},"messages":[]}' | "$p/bin/wsp" digest | jq -e '.omitted_bulk_count==0' >/dev/null
echo 'PASS installed digest runs'
printf '%s\n' '{"healthcare":["@example.invalid"],"priority":[]}' > "$c/wandering-sparrow/rules.json"
sh install/install.sh "$p" "$c" >/dev/null
grep -q '@example.invalid' "$c/wandering-sparrow/rules.json"
[ -L "$p/libexec/wandering-sparrow/previous" ]
echo 'PASS reinstall keeps configuration and previous release'
sh install/install.sh "$p" "$c" >/dev/null
[ "$(find "$p/libexec/wandering-sparrow/releases" -mindepth 1 -maxdepth 1 -type d | wc -l)" -eq 2 ]
echo 'PASS third install preserves only current and previous'
mkdir "$p/libexec/wandering-sparrow/install.lock"
rc=0;sh install/install.sh "$p" "$c" >/dev/null 2>&1 || rc=$?
[ "$rc" -ne 0 ]
echo 'PASS concurrent install refuses'
