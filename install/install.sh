#!/bin/sh
# Native Debian/Linux install after test. Never sudo, connect to a network, or start a service.
set -eu
usage(){ echo "usage: install.sh ABSOLUTE_PREFIX ABSOLUTE_CONFIG_HOME | --repair-launcher ABSOLUTE_PREFIX | --rollback ABSOLUTE_PREFIX releases/release.XXXXXX" >&2; exit 2; }
case "${1:-}" in
--rollback)
    [ "$#" -eq 3 ] || usage
    mode=rollback; prefix=$2; target=$3 ;;
--repair-launcher)
    [ "$#" -eq 2 ] || usage
    mode=repair; prefix=$2 ;;
*)
    [ "$#" -eq 2 ] || usage
    mode=install; prefix=$1; config=$2
    case "$config" in /*) ;; *) exit 2;; esac
    [ "$config" != / ] || exit 2 ;;
esac
case "$prefix" in /*) ;; *) exit 2;; esac
[ "$prefix" != / ] || exit 2
required='mv cmp readlink mkdir rm cat'
case "$mode" in
    rollback) required="$required ln" ;;
    repair) required="$required install mktemp" ;;
    install) required="$required ln install mktemp jq python3 curl chmod basename" ;;
esac
for c in $required; do command -v "$c" >/dev/null || { echo "Missing required tool: $c" >&2; exit 2; }; done
root="$prefix/libexec/wandering-sparrow"
wsp="$prefix/bin/wsp"
if [ -L "$prefix/bin" ] || [ -L "$root/releases" ]; then
    echo "Unexpected symlink for bin or releases directory; refusing" >&2
    exit 2
fi
if [ "$mode" = install ] && [ ! -L "$root/current" ]; then
    install -d -m 755 "$prefix/bin" "$root/releases"
elif [ ! -d "$root/releases" ] || [ ! -d "$prefix/bin" ]; then
    echo "Missing installation directories; refusing" >&2
    exit 2
fi
lock="$root/install.lock"
mkdir "$lock" || { echo "Another installation holds the lock (inspect before removing)" >&2; exit 2; }
stage=''; bin_tmp=''
cleanup(){
    # The pointer rename may have succeeded even if mv reported failure.
    if [ -n "$stage" ] && ! [ "$root/current" -ef "$stage" ]; then
        rm -rf -- "$stage"
    fi
    if [ -n "$bin_tmp" ]; then rm -f -- "$bin_tmp"; fi
    rm -rf -- "$lock"
}
trap cleanup EXIT
trap 'exit 2' HUP INT TERM
regular_file(){ [ -f "$1" ] && [ ! -L "$1" ]; }
executable(){ regular_file "$1" && [ -x "$1" ]; }
valid_release(){
    case "$1" in releases/release.[A-Za-z0-9][A-Za-z0-9][A-Za-z0-9][A-Za-z0-9][A-Za-z0-9][A-Za-z0-9]) ;; *) return 1;; esac
    [ -d "$root/$1" ] && [ ! -L "$root/$1" ] &&
      regular_file "$root/$1/.wsp-release-v1" &&
      [ "$(cat "$root/$1/.wsp-release-v1")" = "wandering-sparrow-release-v1" ]
}
case "$0" in */*) loader=${0%/*}/wsp ;; *) loader=./wsp ;; esac
compatible_launcher(){
    regular_file "$1" || return 1
    [ "$mode" = rollback ] || { regular_file "$loader" && cmp -s "$loader" "$1"; }
}
old=''; old_previous=''
if [ -L "$root/current" ]; then
    old=$(readlink "$root/current")
    if ! valid_release "$old" || ! [ "$root/current" -ef "$root/$old" ]; then
        echo "Unknown current release; refusing" >&2; exit 2
    fi
    if [ -e "$root/$old/previous-release" ] || [ -L "$root/$old/previous-release" ]; then
        regular_file "$root/$old/previous-release" || exit 2
        old_previous=$(cat "$root/$old/previous-release")
        if [ "$old_previous" = "$old" ] || ! valid_release "$old_previous"; then
            echo "Unknown previous release; refusing" >&2; exit 2
        fi
    fi
elif [ -e "$root/current" ]; then echo "Unexpected current path" >&2; exit 2; fi
# Even when bin/wsp is absent, only recover a loader matching this checkout.
if [ -n "$old" ] && ! compatible_launcher "$root/$old/launcher"; then
    echo "Unknown or incompatible release launcher; refusing" >&2; exit 2
fi
present=0
if [ -e "$wsp" ] || [ -L "$wsp" ]; then
    if [ -z "$old" ] || ! executable "$wsp" || ! cmp -s "$wsp" "$root/$old/launcher"; then
        echo "Unknown or incompatible existing wsp launcher; refusing" >&2; exit 2
    fi
    present=1
fi
if [ "$mode" = rollback ]; then
    # Reuse the two existing releases; only small metadata and one link
    # change. Explicitly quiesce callers before switching or pruning.
    if [ "$present" -ne 1 ] || ! valid_release "$target" ||
       { [ "$target" != "$old" ] && [ "$target" != "$old_previous" ]; } ||
       ! regular_file "$root/$target/launcher" || ! cmp -s "$wsp" "$root/$target/launcher" ||
       ! executable "$root/$target/dispatch" || [ -L "$root/$target/previous-release" ] ||
       { [ -e "$root/$target/previous-release" ] && [ ! -f "$root/$target/previous-release" ]; }; then
        echo "No compatible rollback target; refusing" >&2; exit 2
    fi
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
stage_launcher(){
    bin_tmp=$(mktemp "$prefix/bin/.wsp.XXXXXX")
    install -m 755 "$1" "$bin_tmp"
}
publish_launcher(){
    # Some versions of mv -n succeed even when they skipped a late conflict.
    if mv -nT -- "$bin_tmp" "$wsp" && [ ! -e "$bin_tmp" ] && executable "$wsp"; then
        bin_tmp=''
    else
        rc=$?
        echo "Launcher publication failed. Inspect bin/wsp, then run sh install/install.sh --repair-launcher with the same prefix." >&2
        exit "$rc"
    fi
}
# A failed first publication can leave a committed release without a command.
# Finish that install under the same lock, without inventing a predecessor.
if [ "$mode" = repair ] || { [ -n "$old" ] && [ "$present" -eq 0 ]; }; then
    if [ -z "$old" ] || [ ! -x "$root/$old/launcher" ] || ! executable "$root/$old/dispatch"; then
        echo "No usable current release for launcher repair; refusing" >&2; exit 2
    fi
    if [ "$present" -eq 1 ]; then
        echo 'Launcher is already installed; no change.'
        exit 0
    fi
    stage_launcher "$root/$old/launcher"
    publish_launcher
    printf 'Restored %s for %s. No upgrade or configuration changes made.\n' "$wsp" "$old"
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
regular_file "$loader" || exit 2
install -m 755 "$loader" "$stage/launcher"
printf '%s\n' wandering-sparrow-release-v1 > "$stage/.wsp-release-v1"
[ -z "$old" ] || printf '%s\n' "$old" > "$stage/previous-release"
# Private config is never overwritten. User-local path; no credential contents.
(umask 077; mkdir -p "$config/wandering-sparrow"; if [ ! -e "$config/wandering-sparrow/rules.json" ]; then
  (set -C; printf '%s\n' '{"healthcare":[],"priority":[]}' > "$config/wandering-sparrow/rules.json")
fi)
# New first-install launcher staged, old compatible loader never overwritten.
if [ "$present" -eq 0 ]; then stage_launcher "$stage/launcher"; fi
ln -s "releases/$(basename "$stage")" "$lock/current"
# One pointer commit publishes both release and its rollback reference.
# Atomic visibility, NOT qualified against abrupt physical power loss.
mv -Tf "$lock/current" "$root/current"
stage=''
if [ -n "$bin_tmp" ]; then publish_launcher; fi
# Prune only a marked, validated, previously referenced generated release.
if [ -n "$old_previous" ] && [ "$old_previous" != "$old" ] && valid_release "$old_previous"; then
    rm -rf -- "${root:?}/${old_previous:?}"
fi
printf 'Installed %s/bin/wsp; private rules: %s/wandering-sparrow/rules.json\n' "$prefix" "$config"
echo 'No jobs enabled. No mailbox credentials or live send operations configured.'
