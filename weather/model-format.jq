def ok: type=="number";
def code_emoji:
  if .>=95 then "⛈️" elif .>=71 and .<=77 then "❄️"
  elif .>=85 and .<=86 then "❄️" elif .>=51 and .<=82 then "🌧️"
  elif .>=45 then "🌫️" elif .==0 then "☀️"
  elif .==1 or .==2 then "🌤️" else "☁️" end;
.current as $c | .current_units as $u
| select(($c.time|ok) and $c.time<=$now+300 and $c.time>=$now-7200)
| if $kind=="weather" then
    select(($c.apparent_temperature|ok) and $u.apparent_temperature=="°F" and ($c.weather_code|ok))
    | "\($c.weather_code|code_emoji) Feels like \($c.apparent_temperature|round)°F — MODEL ESTIMATE, not station observation; ECMWF IFS / Open-Meteo; \($c.time|todateiso8601) (https://open-meteo.com/)"
  else
    select(($c.us_aqi|ok) and $c.us_aqi>=0 and $u.us_aqi=="USAQI")
    | "⚠️ US AQI \($c.us_aqi|round) — MODEL ESTIMATE, not monitor observation; CAMS / Open-Meteo; \($c.time|todateiso8601) (https://open-meteo.com/en/docs/air-quality-api)"
  end
