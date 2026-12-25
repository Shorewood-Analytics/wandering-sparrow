#!/bin/sh
set -eu
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
p="$tmp/prefix with space"; c="$tmp/config"
sh install/install.sh "$p" "$c" >/dev/null
{ [ -x "$p/bin/wsp" ] && [ -f "$c/wandering-sparrow/rules.json" ]; } || exit 1
printf 'PASS installed relocated user-local release\n'
printf '2800\n2200\n1600\n1000\n' | "$p/bin/wsp" heartbeat-check 720 1800 2800 | grep -q 'OK heartbeats=4 gaps=0'
echo 'PASS installed C tool runs through launcher'
printf '{"messages":[]}' | XDG_CONFIG_HOME="$c" "$p/bin/wsp" digest | jq -e '.omitted_bulk_count==0' >/dev/null
echo 'PASS installed digest runs'
printf '%s\n' '{"healthcare":["@example.invalid"],"priority":[]}' > "$c/wandering-sparrow/rules.json"
sh install/install.sh "$p" "$c" >/dev/null
grep -q '@example.invalid' "$c/wandering-sparrow/rules.json"
[ -f "$p/libexec/wandering-sparrow/current/previous-release" ]
echo 'PASS reinstall keeps configuration and previous release'
printf '%s' '{"messages":[{"id":"1","epoch":1,"sender":"notice@example.invalid","subject":"Notice","preview":"Routine","bulk":true,"direct":false,"important":false}]}' | XDG_CONFIG_HOME="$c" "$p/bin/wsp" digest | jq -e '.healthcare|length==1' >/dev/null
echo 'PASS installed digest honors private rules config'
printf '%s' '{"messages":[{"id":"1","epoch":1,"sender":"notice@example.invalid","subject":"Notice","preview":"Routine","bulk":true,"direct":false,"important":false}]}' | XDG_CONFIG_HOME="$c" "$p/bin/wsp" classify | jq -e '.[0].importance=="important" and .[0].reason=="healthcare_allowlist"' >/dev/null
echo 'PASS installed classifier explains healthcare priority'
{ [ -f "$p/libexec/wandering-sparrow/current/pool/wsp_pool.h" ] && [ -f "$p/libexec/wandering-sparrow/current/pool/libwsp_pool.a" ]; } || exit 1
echo 'PASS installed native pool header and static archive'
sh install/install.sh "$p" "$c" >/dev/null
[ "$(find "$p/libexec/wandering-sparrow/releases" -mindepth 1 -maxdepth 1 -type d | wc -l)" -eq 2 ]
echo 'PASS third install preserves only current and previous'
mkdir "$p/libexec/wandering-sparrow/install.lock"
rc=0;sh install/install.sh "$p" "$c" >/dev/null 2>&1 || rc=$?
[ "$rc" -ne 0 ]
echo 'PASS concurrent install refuses'
root="$p/libexec/wandering-sparrow"
active=$(readlink "$root/current")
prev=$(cat "$root/current/previous-release")
rc=0; sh install/install.sh --rollback "$p" "$prev" >/dev/null 2>&1 || rc=$?
{ [ "$rc" -ne 0 ] && [ "$(readlink "$root/current")" = "$active" ]; } || exit 1
rmdir "$root/install.lock"
echo 'PASS concurrent rollback refuses without pointer change'
sh install/install.sh --rollback "$p" "$prev" >/dev/null
{ [ "$(readlink "$root/current")" = "$prev" ] && [ "$(cat "$root/current/previous-release")" = "$active" ]; } || exit 1
[ "$(find "$root/releases" -mindepth 1 -maxdepth 1 -type d | wc -l)" -eq 2 ]
grep -q '@example.invalid' "$c/wandering-sparrow/rules.json"
printf '2800\n2200\n1600\n1000\n' | "$p/bin/wsp" heartbeat-check 720 1800 2800 | grep -q 'OK heartbeats=4 gaps=0'
echo 'PASS rollback switches exact pointer and leaves configuration and both releases intact'
sh install/install.sh --rollback "$p" "$prev" >/dev/null
[ "$(readlink "$root/current")" = "$prev" ]
echo 'PASS repeated pinned rollback is idempotent'
sh install/install.sh --rollback "$p" "$active" >/dev/null
{ [ "$(readlink "$root/current")" = "$active" ] && [ "$(cat "$root/current/previous-release")" = "$prev" ]; } || exit 1
echo 'PASS reverse rollback restores newer release without rebuild'
mkdir "$tmp/recovery-bin"
for util in mv ln cmp readlink mkdir rm cat; do
    ln -s "$(command -v "$util")" "$tmp/recovery-bin/$util"
done
PATH="$tmp/recovery-bin" /bin/sh install/install.sh --rollback "$p" "$prev" >/dev/null
[ "$(readlink "$root/current")" = "$prev" ]
PATH="$tmp/recovery-bin" /bin/sh install/install.sh --rollback "$p" "$active" >/dev/null
[ "$(readlink "$root/current")" = "$active" ]
echo 'PASS rollback needs only filesystem tools, no build or runtime dependencies'

# Make the candidate invalid; refusal must not alter current selection.
chmod -x "$root/$prev/dispatch"
rc=0; sh install/install.sh --rollback "$p" "$prev" >/dev/null 2>&1 || rc=$?
{ [ "$rc" -ne 0 ] && [ "$(readlink "$root/current")" = "$active" ]; } || exit 1
chmod +x "$root/$prev/dispatch"
echo 'PASS rollback refuses unusable target without switching'
# Simulate a failed final pointer rename after the reverse link is written.
mkdir "$tmp/fault-bin"
real_mv=$(command -v mv)
cat > "$tmp/fault-bin/mv" <<EOF
#!/bin/sh
if [ "\$1" = -Tf ]; then exit 9; fi
exec "$real_mv" "\$@"
EOF
chmod +x "$tmp/fault-bin/mv"
rc=0; PATH="$tmp/fault-bin:$PATH" sh install/install.sh --rollback "$p" "$prev" >/dev/null 2>&1 || rc=$?
{ [ "$rc" -ne 0 ] && [ "$(readlink "$root/current")" = "$active" ] && [ "$(cat "$root/$prev/previous-release")" = "$active" ]; } || exit 1
echo 'PASS failed pointer publication leaves active selection and reverse reference recoverable'
# Refuse a replaced active launcher before cmp can block on a FIFO.
mv "$root/$active/launcher" "$tmp/launcher"
mkfifo "$root/$active/launcher"
rc=0; sh install/install.sh --rollback "$p" "$prev" >/dev/null 2>&1 || rc=$?
{ [ "$rc" -ne 0 ] && [ "$(readlink "$root/current")" = "$active" ]; } || exit 1
rm "$root/$active/launcher"; mv "$tmp/launcher" "$root/$active/launcher"
echo 'PASS rollback rejects nonregular current launcher before comparison'

sh install/install.sh --rollback "$p" "$prev" >/dev/null
sh install/install.sh "$p" "$c" >/dev/null
{ [ "$(cat "$root/current/previous-release")" = "$prev" ] && [ ! -e "$root/$active" ]; } || exit 1
[ "$(find "$root/releases" -mindepth 1 -maxdepth 1 -type d | wc -l)" -eq 2 ]
echo 'PASS upgrade after rollback retains active predecessor and prunes other marked release'
# First install has no previous release.
first="$tmp/first"; sh install/install.sh "$first" "$tmp/firstconfig" >/dev/null
fp=$(readlink "$first/libexec/wandering-sparrow/current")
rc=0; sh install/install.sh --rollback "$first" releases/release.AAAAAA >/dev/null 2>&1 || rc=$?
{ [ "$rc" -ne 0 ] && [ "$(readlink "$first/libexec/wandering-sparrow/current")" = "$fp" ]; } || exit 1
echo 'PASS first install rollback refuses without prior release'
sh install/test-launcher-recovery.sh

q="$tmp/other"; mkdir -p "$q/bin"; printf '%s\n' 'unrelated' > "$q/bin/wsp"
rc=0; sh install/install.sh "$q" "$c" >/dev/null 2>&1 || rc=$?
{ [ "$rc" -ne 0 ] && grep -qx unrelated "$q/bin/wsp"; } || exit 1
echo 'PASS unrelated launcher never overwritten'
printf '%s' '{"messages":[]}' | XDG_CONFIG_HOME="$c" "$p/bin/wsp" brief-scope >"$tmp/scope-output" 2>/dev/null && exit 1
[ ! -s "$tmp/scope-output" ]
(umask 077; printf '%s\n' '{"sources":[{"sender":"notice@example.invalid","care_subject_prefixes":["Appointment"],"exclude_subject_prefixes":["Sign-in"]}]}' > "$c/wandering-sparrow/scope.json")
printf '%s' '{"messages":[]}' | XDG_CONFIG_HOME="$c" "$p/bin/wsp" brief-scope | jq -e '.authorization=="offline_candidates_only"' >/dev/null
echo 'PASS installed strict scope requires private explicit configuration'
printf 'P6\n1 1\n255\n\000\000\000' > "$tmp/a.ppm"
printf 'P6\n1 1\n255\n\000\001\000' > "$tmp/b.ppm"
"$p/bin/wsp" frame-diff "$tmp/a.ppm" "$tmp/b.ppm" | jq -e '.changed_pixels==1' >/dev/null
echo 'PASS installed native frame comparison'
printf '%s' '{"window":{"start":100,"end":200},"expected_ids":[],"messages":[],"date":"Thursday","greeting":"Good morning","signature":["Respectfully,","Assistant"],"records":[]}' | XDG_CONFIG_HOME="$c" "$p/bin/wsp" brief-preview | jq -e '.authorization=="offline_preview_only" and .brief.action=="noop"' >/dev/null
echo 'PASS installed manifest-reconciled offline preview'
(umask 077; printf '%s\n' '{"sources":[{"sender":"notice@example.invalid","care_subject_prefixes":["Appointment"],"exclude_subject_prefixes":["Sign-in"]}],"mailboxes":["synthetic"]}' > "$c/wandering-sparrow/ledger.json")
printf '%s' '{"end":1798131600,"enumerations":[{"mailbox":"synthetic","search_since":"2026-12-22","search_started_epoch":1798131600,"search_completed_epoch":1798131601,"complete":true,"uidvalidity":1,"uids":[],"metadata":[]}],"messages":[],"date":"Thursday","greeting":"Good morning","signature":["Respectfully,","Assistant"],"records":[]}' | XDG_CONFIG_HOME="$c" "$p/bin/wsp" brief-ledger | jq -e '.authorization=="offline_preview_only" and .enumeration.evidence=="caller_supplied_not_provider_verified" and .brief.action=="noop"' >/dev/null
echo 'PASS installed calendar-day enumeration ledger'
rc=0
printf '%s' '{"end":1798131600,"enumerations":[{"mailbox":"synthetic","search_since":"2026-12-22","search_started_epoch":1798131600,"search_completed_epoch":1798131601,"complete":true,"uidvalidity":1,"uids":[],"metadata":[]}],"messages":[],"date":"Thursday","greeting":"Good morning","signature":["Respectfully,","Assistant"],"records":[]}' | XDG_CONFIG_HOME="$c" "$p/bin/wsp" brief-message mock@example.invalid receiver@example.invalid 'Morning briefing' >"$tmp/preview-out" 2>/dev/null || rc=$?
{ [ "$rc" -eq 3 ] && [ ! -s "$tmp/preview-out" ]; } || exit 1
echo 'PASS installed offline brief-message explicit no-op' 
rc=0
"$p/bin/wsp" heartbeat-monitor example repo ops 5 3 "$tmp/nonexistent-token" >"$tmp/monitor-out" 2>/dev/null || rc=$?
{ [ "$rc" -eq 2 ] && [ ! -s "$tmp/monitor-out" ]; } || exit 1
echo 'PASS installed heartbeat monitor denies missing credential without network'
rc=0
printf '%s\n' '{}' | XDG_CONFIG_HOME="$tmp/absent-collection-config" "$p/bin/wsp" brief-collect >"$tmp/collect-out" 2>/dev/null || rc=$?
{ [ "$rc" -eq 2 ] && [ ! -s "$tmp/collect-out" ]; } || exit 1
echo 'PASS installed explicit collector refuses absent private configuration without network'

rc=0
printf '%s\n' '{}' | XDG_CONFIG_HOME="$tmp/absent-collection-config" "$p/bin/wsp" brief-collect --all-mail >"$tmp/collect-all-out" 2>/dev/null || rc=$?
{ [ "$rc" -eq 2 ] && [ ! -s "$tmp/collect-all-out" ]; } || exit 1
echo 'PASS installed explicit All Mail collector refuses absent private configuration without network'
rc=0
printf '%s\n' '{}' | XDG_CONFIG_HOME="$tmp/absent-collection-config" "$p/bin/wsp" brief-collect --all-mail --preview-message mock@example.invalid receiver@example.invalid 'Morning briefing' >"$tmp/collect-preview-out" 2>/dev/null || rc=$?
{ [ "$rc" -eq 2 ] && [ ! -s "$tmp/collect-preview-out" ]; } || exit 1
echo 'PASS installed direct MIME collection refuses absent private configuration without network'

printf 'From: mcinfo@ups.com\r\nSubject: UPS Update: Package Scheduled for Delivery Today\r\n\r\nTracking Number: 1Z1234567890123456\r\nDelivery Window: 9:00am to 12:30pm\r\n' | "$p/bin/wsp" parcel-candidate 2026-12-24 | jq -e '.tracking_candidate=="1Z1234567890123456" and .window.end=="2026-12-24T12:30:00" and .carrier_status=="not_checked"' >/dev/null
echo 'PASS installed unified parcel email candidate'
rc=0
printf '%s\n' '{}' | XDG_CONFIG_HOME="$tmp/absent-collection-config" "$p/bin/wsp" parcel-collect >"$tmp/parcel-collect-out" 2>/dev/null || rc=$?
{ [ "$rc" -eq 2 ] && [ ! -s "$tmp/parcel-collect-out" ]; } || exit 1
echo 'PASS installed parcel collector refuses absent private configuration without network'
