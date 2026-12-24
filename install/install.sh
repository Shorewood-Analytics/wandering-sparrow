#!/bin/sh
# Debian/Linux user-local install, after 'make test'. No sudo or network operations.
set -eu
[ "$#" -eq 2 ] || { echo "usage: install.sh ABSOLUTE_PREFIX ABSOLUTE_CONFIG_HOME" >&2; exit 2; }
prefix=$1; config=$2
case "$prefix" in /*) ;; *) exit 2;; esac
case "$config" in /*) ;; *) exit 2;; esac
[ "$prefix" != / ] && [ "$config" != / ] || exit 2
for c in install mktemp mv ln jq python3 curl; do command -v "$c" >/dev/null || { echo "Missing required tool: $c" >&2; exit 2; }; done
root="$prefix/libexec/wandering-sparrow"
# Refuse parallel installs without touching the active release.
install -d -m 755 "$prefix/bin" "$root/releases"
lock="$root/install.lock"
mkdir "$lock" || { echo "Another installation holds the lock (inspect before removing)" >&2; exit 2; }
stage=''; switched=0; bin_tmp=''
cleanup(){
    if [ "$switched" -eq 0 ] && [ -n "$stage" ]; then
        # A signal after the commit rename must not delete the active release.
        pointed=$(readlink "$root/current" 2>/dev/null || true)
        if [ "$pointed" != "releases/$(basename "$stage")" ]; then rm -rf -- "$stage"; fi
    fi
    if [ -n "$bin_tmp" ]; then rm -f -- "$bin_tmp"; fi
    rm -rf -- "$lock"
}
trap cleanup EXIT
trap 'exit 2' HUP INT TERM
stage=$(mktemp -d "$root/releases/release.XXXXXX")
chmod 755 "$stage"
install -d -m 755 "$stage/weather" "$stage/deliveries" "$stage/briefing"
for f in github-branch heartbeat-check heartbeat-summary mail-filter; do install -m 755 "$f" "$stage/$f"; done
for f in airnow-select airnow-site weather.sh forecast-brief.sh; do install -m 755 "weather/$f" "$stage/weather/$f"; done
for f in weather-format.jq model-format.jq forecast-brief.jq; do install -m 644 "weather/$f" "$stage/weather/$f"; done
for f in normalize-mail.py fedex-candidate.jq; do install -m 644 "deliveries/$f" "$stage/deliveries/$f"; done
for f in digest-rank.jq compose.jq; do install -m 644 "briefing/$f" "$stage/briefing/$f"; done
install -m 755 install/pi-audit.sh "$stage/pi-audit.sh"
# Private config skeleton; never overwrite existing config or add credentials.
(umask 077; mkdir -p "$config/wandering-sparrow"; if [ ! -e "$config/wandering-sparrow/rules.json" ]; then
  (set -C; printf '%s\n' '{"healthcare":[],"priority":[]}' > "$config/wandering-sparrow/rules.json")
fi)
# Stable launcher written on same filesystem; old launcher is equivalent on upgrade.
install -m 755 install/wsp "$lock/wsp"
# Avoid cross-filesystem rename of launcher when bin is on a separate mount.
bin_tmp=$(mktemp "$prefix/bin/.wsp.XXXXXX")
install -m 755 "$lock/wsp" "$bin_tmp"
mv -fT -- "$bin_tmp" "$prefix/bin/wsp"
bin_tmp=''
old_previous=''
if [ -L "$root/previous" ]; then
  old_previous=$(readlink "$root/previous")
  case "$old_previous" in releases/release.[A-Za-z0-9][A-Za-z0-9][A-Za-z0-9][A-Za-z0-9][A-Za-z0-9][A-Za-z0-9]) ;; *) echo "Unexpected previous pointer" >&2; exit 2;; esac
elif [ -e "$root/previous" ]; then echo "Unexpected previous pointer" >&2; exit 2; fi
old=''
if [ -L "$root/current" ]; then
  old=$(readlink "$root/current")
  case "$old" in releases/release.[A-Za-z0-9][A-Za-z0-9][A-Za-z0-9][A-Za-z0-9][A-Za-z0-9][A-Za-z0-9]) ln -s "$old" "$lock/previous"; mv -Tf "$lock/previous" "$root/previous";; *) echo "Unexpected current link; refusing update" >&2; exit 2;; esac
elif [ -e "$root/current" ]; then echo "Unexpected existing release pointer" >&2; exit 2; fi
ln -s "releases/$(basename "$stage")" "$lock/current"
# Commit point: after this rename, current resolves to the complete new release.
mv -Tf "$lock/current" "$root/current"
switched=1
# Prune only an exact, previously generated release no longer referenced.
if [ -n "$old_previous" ] && [ "$old_previous" != "$old" ] &&
   [ "$old_previous" != "releases/$(basename "$stage")" ]; then
    rm -rf -- "$root/$old_previous"
fi
printf 'Installed %s/bin/wsp; private rules: %s/wandering-sparrow/rules.json\n' "$prefix" "$config"
echo 'No jobs enabled. No mailbox credentials or live send operations configured.'
