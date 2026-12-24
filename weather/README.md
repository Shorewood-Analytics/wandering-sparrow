# Keyless weather and AQI pilot

US reporting areas and nearest NOAA/NWS station; no hardcoded ZIP, coordinates, station, key, account, or live data files.

Build with C17, make and libcurl headers. Runtime uses the native C tools curl and jq, plus the small selector and POSIX shell. Python is only the synthetic test harness.

```sh
make
make test
sh weather.sh "$ZIP"
sh weather.sh "$LAT" "$LON" "$AREA" "$STATE"
# Personal, noncommercial use only, explicitly opt into the independent modeled backup:
sh weather.sh --personal-model-fallback "$LAT" "$LON" "$AREA" "$STATE"
```

With a ZIP, use AirNow's public ZIP-to-reporting-area mapping; no guessing if unavailable or ambiguous. With coordinates, explicitly supply the AirNow reporting area and state. Coordinates are sent only to the public weather APIs; no credentials. If the federal ZIP mapping is down, use coordinates already provided by the caller.

Weather: NWS point discovery and the first available fresh station among the first three returned. Display the reported wind chill or heat index before actual air temperature, condition emoji, source and timestamp. If neither index is reported, say unavailable, not an invented feels-like temperature.

AQI: EPA AirNow public reportingarea.dat. Read only the observation rows, not forecasts or yesterday's maximum. Match the exact reporting area and state, select latest observation timestamp, report highest reported AQI and individual pollutant indices. Preliminary monitor-based reporting-area data, not a personal exposure reading. Reject stale (over two hours), ambiguous/conflicting, future or malformed matching data. Official source: https://docs.airnowapi.org/docs/ReportingAreaFactSheet.pdf and https://docs.airnowapi.org/faq.

Site-level concentrations: AirNow HourlyAQObs files are selected using the current UTC hour; choose the nearest fresh measured site separately for each pollutant within SITE_RADIUS_KM (default 25 km). Display raw pollutant values, units, site ID, distance, measurement time, and site AQI where available. Do not combine readings from different sites into a fictitious local AQI.

Optional backup: explicitly selected ECMWF IFS weather and CAMS air-quality model estimates via Open-Meteo are distinct from measured AirNow/NWS results. Free hosted endpoint is for noncommercial use only (https://open-meteo.com/en/terms); do not enable for other purposes or assume equal accuracy. Results include source and time. Do not present modeled AQI as measured, or use preliminary readings as regulatory data. For urgent health decisions, consult current local official information.

Bounded per-request time, file size, input line length; temporary files preferably in /dev/shm on Linux and removed after use. No persistent database, background polling, mail send, or deployment included. For regular checks avoid refetching the nationwide AQI and ZIP files unnecessarily; cache on a properly selected RAM-backed store, subject to freshness and source update cadence. New builds should test actual target toolchain and runtime.

Morning briefing forecast helper: `sh forecast-brief.sh --personal "$LAT" "$LON" "$IANA_TIMEZONE"` emits the compact current apparent temperature, full day's forecast apparent high, current modeled US AQI and highest remaining forecast-hour AQI. It rejects missing/stale/invalid hours rather than guessing. Models explicitly selected: ECMWF IFS 0.25° weather, CAMS global air quality (about 45 km model grid). A query at neighborhood coordinates is not a neighborhood-resolution measurement. This is a model estimate; keep source attribution in any downstream display or email, and use the independent station output when measured local concentration is needed. Do not substitute the regional AirNow AQI into the briefing's local AQI or remaining-hour forecast fields.
