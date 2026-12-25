#!/bin/sh
# Native Debian/Linux install after test. Never sudo, connect to a network, or start a service.
set -eu
usage(){ echo "usage: install.sh ABSOLUTE_PREFIX ABSOLUTE_CONFIG_HOME | --rollback ABSOLUTE_PREFIX releases/release.XXXXXX" >&2; exit 2; }
rollback=0
if [ "${1:-}" = --rollback ]; then
    [ "$#" -eq 3 ] || usage
    rollback=1; prefix=$2; target=$3
else
    [ "$#" -eq 2 ] || usage
    prefix=$1; config=$2
    case "$config" in /*) ;; *) exit 2;; esac
    [ "$config" != / ] || exit 2
fi
case "$prefix" in /*) ;; *) exit 2;; esac
[ "$prefix" != / ] || exit 2
required='mv ln cmp readlink mkdir rm cat'
[ "$rollback" -eq 1 ] || required="$required install mktemp jq python3 curl chmod basename"
for c in $required; do command -v "$c" >/dev/null || { echo "Missing required tool: $c" >&2; exit 2; }; done
root="$prefix/libexec/wandering-sparrow"
if [ "$rollback" -eq 1 ]; then
    [ -d "$root/releases" ] && [ ! -L "$root/releases" ] || exit 2
else
    install -d -m 755 "$prefix/bin" "$root/releases"
fi
lock="$root/install.lock"
mkdir "$lock" || { echo "Another installation holds the lock (inspect before removing)" >&2; exit 2; }
stage=''; bin_tmp=''
cleanup(){
    if [ -n "$stage" ]; then
        pointed=$(readlink "$root/current" 2>/dev/null || true)
        if [ "$pointed" != "releases/$(basename "$stage")" ]; then rm -rf -- "$stage"; fi
    fi
    if [ -n "$bin_tmp" ]; then rm -f -- "$bin_tmp"; fi
    rm -rf -- "$lock"
}
trap cleanup EXIT
trap 'exit 2' HUP INT TERM
valid_release(){
    case "$1" in releases/release.[A-Za-z0-9][A-Za-z0-9][A-Za-z0-9][A-Za-z0-9][A-Za-z0-9][A-Za-z0-9]) ;; *) return 1;; esac
    [ -d "$root/$1" ] && [ ! -L "$root/$1" ] &&
      [ -f "$root/$1/.wsp-release-v1" ] && [ ! -L "$root/$1/.wsp-release-v1" ] &&
      [ "$(cat "$root/$1/.wsp-release-v1")" = "wandering-sparrow-release-v1" ]
}
old=''; old_previous=''
if [ -L "$root/current" ]; then
    old=$(readlink "$root/current")
    valid_release "$old" || { echo "Unknown current release; refusing" >&2; exit 2; }
    if [ -e "$root/$old/previous-release" ] || [ -L "$root/$old/previous-release" ]; then
        [ -f "$root/$old/previous-release" ] && [ ! -L "$root/$old/previous-release" ] || exit 2
        old_previous=$(cat "$root/$old/previous-release")
        [ "$old_previous" != "$old" ] && valid_release "$old_previous" || { echo "Unknown previous release; refusing" >&2; exit 2; }
    fi
elif [ -e "$root/current" ]; then echo "Unexpected current path" >&2; exit 2; fi
if [ -e "$prefix/bin/wsp" ] || [ -L "$prefix/bin/wsp" ]; then
    [ -f "$prefix/bin/wsp" ] && [ ! -L "$prefix/bin/wsp" ] && [ -n "$old" ] &&
      [ -f "$root/$old/launcher" ] && [ ! -L "$root/$old/launcher" ] &&
      cmp -s "$prefix/bin/wsp" "$root/$old/launcher" &&
      { [ "$rollback" -eq 1 ] || cmp -s install/wsp "$root/$old/launcher"; } ||
      { echo "Unknown or incompatible existing wsp launcher; refusing" >&2; exit 2; }
fi
if [ "$rollback" -eq 1 ]; then
    # Reuse the two existing releases; only small metadata and one link
    # change. Explicitly quiesce callers before switching or pruning.
    [ -n "$old" ] && [ -f "$prefix/bin/wsp" ] && [ -x "$prefix/bin/wsp" ] &&
      valid_release "$target" && { [ "$target" = "$old" ] || [ "$target" = "$old_previous" ]; } &&
      [ -f "$root/$target/launcher" ] && [ ! -L "$root/$target/launcher" ] &&
      cmp -s "$prefix/bin/wsp" "$root/$target/launcher" &&
      [ -f "$root/$target/dispatch" ] && [ -x "$root/$target/dispatch" ] &&
      [ ! -L "$root/$target/dispatch" ] &&
      [ ! -L "$root/$target/previous-release" ] &&
      { [ ! -e "$root/$target/previous-release" ] || [ -f "$root/$target/previous-release" ]; } ||
      { echo "No compatible rollback target; refusing" >&2; exit 2; }
    if [ "$target" = "$old" ]; then
        echo 'Requested release is already active; no change.'
        exit 0
    fi
    # First write the reverse reference. An interruption here still leaves
    # the current pointer unchanged and both releases usable. Repeating
    # the same explicitly pinned target (after stale lock inspection) is safe,
    # even if the prior attempt switched the pointer before losing its receipt.
    printf '%s\n' "$old" > "$lock/previous-release"
    ln -s "$target" "$lock/current"
    mv -fT "$lock/previous-release" "$root/$target/previous-release"
    mv -Tf "$lock/current" "$root/current"
    echo 'Switched to previous installed release; no configuration or services changed.'
    exit 0
fi
stage=$(mktemp -d "$root/releases/release.XXXXXX")
chmod 755 "$stage"
install -d -m 755 "$stage/weather" "$stage/deliveries" "$stage/briefing" "$stage/heartbeat" "$stage/pdf" "$stage/pool" "$stage/vision"
for f in github-branch heartbeat-check heartbeat-summary mail-filter mail-fetch mail-send; do install -m 755 "$f" "$stage/$f"; done
for f in airnow-select airnow-site weather.sh forecast-brief.sh; do install -m 755 "weather/$f" "$stage/weather/$f"; done
for f in weather-format.jq model-format.jq forecast-brief.jq; do install -m 644 "weather/$f" "$stage/weather/$f"; done
for f in normalize-mail.py intake.py parcel-candidate.py parcel-collect.py fedex-candidate.jq; do install -m 644 "deliveries/$f" "$stage/deliveries/$f"; done
for f in digest-rank.jq classify-rank.jq run-rules.py brief-message.py collect.py digest-lib.jq compose.jq scope.jq; do install -m 644 "briefing/$f" "$stage/briefing/$f"; done
install -m 644 pool/wsp_pool.h pool/libwsp_pool.a "$stage/pool/"
install -m 755 vision/frame-diff "$stage/vision/frame-diff"
install -m 755 pdf/preview.sh "$stage/pdf/preview.sh"
install -m 755 heartbeat/publish.sh "$stage/heartbeat/publish.sh"
install -m 644 heartbeat/monitor.py "$stage/heartbeat/monitor.py"
install -m 755 install/pi-audit.sh "$stage/pi-audit.sh"
install -m 755 install/dispatch "$stage/dispatch"
install -m 755 install/wsp "$stage/launcher"
printf '%s\n' wandering-sparrow-release-v1 > "$stage/.wsp-release-v1"
[ -z "$old" ] || printf '%s\n' "$old" > "$stage/previous-release"
# Private config is never overwritten. User-local path; no credential contents.
(umask 077; mkdir -p "$config/wandering-sparrow"; if [ ! -e "$config/wandering-sparrow/rules.json" ]; then
  (set -C; printf '%s\n' '{"healthcare":[],"priority":[]}' > "$config/wandering-sparrow/rules.json")
fi)
# New first-install launcher staged, old compatible loader never overwritten.
if [ ! -e "$prefix/bin/wsp" ]; then
    bin_tmp=$(mktemp "$prefix/bin/.wsp.XXXXXX")
    install -m 755 install/wsp "$bin_tmp"
fi
ln -s "releases/$(basename "$stage")" "$lock/current"
# One pointer commit publishes both release and its rollback reference.
# Atomic visibility, NOT qualified against abrupt physical power loss.
mv -Tf "$lock/current" "$root/current"
if [ -n "$bin_tmp" ]; then mv -fT -- "$bin_tmp" "$prefix/bin/wsp"; bin_tmp=''; fi
# Prune only a marked, validated, previously referenced generated release.
if [ -n "$old_previous" ] && [ "$old_previous" != "$old" ] && valid_release "$old_previous"; then
    rm -rf -- "$root/$old_previous"
fi
printf 'Installed %s/bin/wsp; private rules: %s/wandering-sparrow/rules.json\n' "$prefix" "$config"
echo 'No jobs enabled. No mailbox credentials or live send operations configured.'
