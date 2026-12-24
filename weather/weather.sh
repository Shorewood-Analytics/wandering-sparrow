#!/bin/sh
# Keyless official US weather + observed AQI; optional personal-use modeled fallback.
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
usage(){ echo 'usage: weather.sh [--personal-model-fallback] ZIP | LAT LON AREA STATE' >&2; exit 2; }
model=0
if [ "${1:-}" = --personal-model-fallback ]; then model=1; shift; fi
case "$#" in 1|4) ;; *) usage;; esac
base="${WEATHER_TMPDIR:-${TMPDIR:-/tmp}}"
if [ -z "${WEATHER_TMPDIR:-}" ] && [ -d /dev/shm ] && [ -w /dev/shm ]; then base=/dev/shm; fi
tmp=$(mktemp -d "$base/weather.XXXXXX")
trap 'rm -rf "$tmp"' EXIT HUP INT TERM
get(){ curl -fsS --proto '=https' --connect-timeout 5 --max-time 15 --max-filesize "$2" -A 'portable-weather-pilot/0.1' -H 'Accept: application/json' -o "$3" "$1"; }
if [ "$#" -eq 1 ]; then
  case "$1" in [0-9][0-9][0-9][0-9][0-9]) ;; *) usage;; esac
  get https://files.airnowtech.org/airnow/today/cityzipcodes.csv 8388608 "$tmp/zips" || { echo 'ZIP lookup unavailable; use runtime LAT LON AREA STATE' >&2; exit 1; }
  mapping=$("$dir/airnow-select" zip "$1" < "$tmp/zips") || { echo 'No unambiguous reporting area for ZIP' >&2; exit 1; }
  IFS="$(printf '\t')" read -r area state lat lon <<EOM
$mapping
EOM
else
  lat=$1; lon=$2; area=$3; state=$4
fi
# Strict coordinate validation; decimal-only, no URL injection.
jq -en --arg lat "$lat" --arg lon "$lon" '([$lat,$lon]|all(test("^-?[0-9]+(\\.[0-9]+)?$"))) and ($lat|tonumber)>=-90 and ($lat|tonumber)<=90 and ($lon|tonumber)>=-180 and ($lon|tonumber)<=180' >/dev/null || usage
now=$(date +%s)
weather_ok=0; air_ok=0
if get "https://api.weather.gov/points/$lat,$lon" 262144 "$tmp/point"; then
  stations=$(jq -er '.properties.observationStations|select(type=="string" and test("^https://api\\.weather\\.gov/gridpoints/[A-Z]{3}/-?[0-9]+,-?[0-9]+/stations$"))' "$tmp/point") || stations=''
  if [ -n "$stations" ] && get "$stations" 2097152 "$tmp/stations"; then
    # Use provider order rather than sort for station proximity.
    candidates=$(jq -r '[.features[]?.properties.stationIdentifier|select(type=="string" and test("^[A-Z0-9]{3,8}$"))]|.[:3][]' "$tmp/stations") || candidates=''
    for station in $candidates; do
      if get "https://api.weather.gov/stations/$station/observations/latest" 262144 "$tmp/obs" &&
         jq -er --arg station "$station" --argjson now "$now" -f "$dir/weather-format.jq" "$tmp/obs"; then weather_ok=1;break;fi
    done
  fi
fi
if get https://files.airnowtech.org/airnow/today/reportingarea.dat 8388608 "$tmp/aqi" &&
   "$dir/airnow-select" aqi "$area" "$state" "$now" < "$tmp/aqi"; then air_ok=1;fi
# No silent substitution of a model estimate for observations.
site_ok=0
for lag in 1 2; do
  path=$("$dir/airnow-site" path "$now" "$lag") || break
  if get "https://files.airnowtech.org$path" 8388608 "$tmp/site" &&
     "$dir/airnow-site" "$lat" "$lon" "${SITE_RADIUS_KM:-25}" "$now" < "$tmp/site"; then
    site_ok=1; break
  fi
done
[ "$site_ok" -eq 1 ] || echo '⚠️ Fresh site-level pollutant observations unavailable'
if [ "$model" -eq 1 ] && [ "$weather_ok" -eq 0 ]; then
  if get "https://api.open-meteo.com/v1/forecast?latitude=$lat&longitude=$lon&models=ecmwf_ifs025&current=temperature_2m,apparent_temperature,weather_code&temperature_unit=fahrenheit&timezone=GMT&timeformat=unixtime" 262144 "$tmp/model-w" &&
     jq -er --argjson now "$now" --arg kind weather -f "$dir/model-format.jq" "$tmp/model-w"; then weather_ok=1;fi
fi
if [ "$model" -eq 1 ] && [ "$air_ok" -eq 0 ]; then
  if get "https://air-quality-api.open-meteo.com/v1/air-quality?latitude=$lat&longitude=$lon&domains=cams_global&current=us_aqi,pm2_5,pm10&timezone=GMT&timeformat=unixtime" 262144 "$tmp/model-a" &&
     jq -er --argjson now "$now" --arg kind air -f "$dir/model-format.jq" "$tmp/model-a"; then air_ok=1;fi
fi
[ "$weather_ok" -eq 1 ] || echo '⚠️ Weather unavailable'
[ "$air_ok" -eq 1 ] || echo '⚠️ Fresh observed AirNow AQI unavailable'
[ "$weather_ok" -eq 1 ] && [ "$air_ok" -eq 1 ]
