#!/bin/sh
# Personal-use model forecast; explicit opt-in. No coordinates or zone are baked in.
set -eu
[ "$#" -eq 4 ] && [ "$1" = --personal ] || { echo 'usage: forecast-brief.sh --personal LAT LON IANA_TIMEZONE' >&2; exit 2; }
lat=$2;lon=$3;tz=$4
jq -en --arg lat "$lat" --arg lon "$lon" --arg tz "$tz" '([$lat,$lon]|all(test("^-?[0-9]+(\\.[0-9]+)?$"))) and ($lat|tonumber)>=-90 and ($lat|tonumber)<=90 and ($lon|tonumber)>=-180 and ($lon|tonumber)<=180 and ($tz|test("^[A-Za-z0-9_+/-]{1,80}$"))' >/dev/null
dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
base="${WEATHER_TMPDIR:-${TMPDIR:-/tmp}}";if [ -z "${WEATHER_TMPDIR:-}" ] && [ -d /dev/shm ] && [ -w /dev/shm ]; then base=/dev/shm;fi
tmp=$(mktemp -d "$base/weather-forecast.XXXXXX");trap 'rm -rf "$tmp"' EXIT HUP INT TERM
# Explicit model choice separates weather fallback from NOAA model selection.
curl -fsS --proto '=https' --connect-timeout 5 --max-time 15 --max-filesize 262144 --get https://api.open-meteo.com/v1/forecast --data-urlencode "latitude=$lat" --data-urlencode "longitude=$lon" --data-urlencode "timezone=$tz" --data-urlencode forecast_days=1 --data-urlencode timeformat=unixtime --data-urlencode models=ecmwf_ifs025 --data-urlencode current=apparent_temperature,weather_code --data-urlencode hourly=apparent_temperature,weather_code --data-urlencode temperature_unit=fahrenheit -o "$tmp/wx" &
p1=$!
curl -fsS --proto '=https' --connect-timeout 5 --max-time 15 --max-filesize 262144 --get https://air-quality-api.open-meteo.com/v1/air-quality --data-urlencode "latitude=$lat" --data-urlencode "longitude=$lon" --data-urlencode "timezone=$tz" --data-urlencode forecast_days=1 --data-urlencode timeformat=unixtime --data-urlencode domains=cams_global --data-urlencode current=us_aqi --data-urlencode hourly=us_aqi -o "$tmp/aq" &
p2=$!
rc=0;wait "$p1" || rc=1;wait "$p2" || rc=1;[ "$rc" -eq 0 ]
jq -ner --argjson now "$(date +%s)" --arg tz "$tz" --slurpfile w "$tmp/wx" --slurpfile a "$tmp/aq" -f "$dir/forecast-brief.jq"
