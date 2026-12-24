def emoji:
  ascii_downcase | if test("thunder|lightning") then "⛈️"
  elif test("snow|blizzard|ice|sleet|freezing") then "❄️"
  elif test("rain|drizzle|shower") then "🌧️"
  elif test("fog|mist|haze|smoke") then "🌫️"
  elif test("partly|mostly.*clear|mostly.*sunny") then "🌤️"
  elif test("cloud|overcast") then "☁️"
  elif test("clear|sunny|fair") then "☀️" else "🌡️" end;
def celsius:
  if type=="object" and .unitCode=="wmoUnit:degC" and .qualityControl=="V" and (.value|type=="number") and .value>=-150 and .value<=100 then .value else null end;
def f: (. * 1.8 + 32 | round);
def text_safe: if type=="string" then (explode|map(select(.>=32 and .!=127))|implode|.[0:100]) else "Conditions unavailable" end;
.properties as $p
| select($p.station == ("https://api.weather.gov/stations/"+$station))
| ($p.timestamp|sub("\\+00:00$";"Z")|fromdateiso8601) as $t
| select($t <= $now+300 and $t >= $now-7200)
| ($p.temperature|celsius) as $air
| select($air!=null)
| ($p.windChill|celsius) as $wc
| ($p.heatIndex|celsius) as $hi
| (($p.textDescription|text_safe)) as $conditions
| (if $wc!=null and $hi!=null then "Feels-like index ambiguous"
   elif $wc!=null then "Feels like \($wc|f)°F (wind chill)"
   elif $hi!=null then "Feels like \($hi|f)°F (heat index)"
   else "Feels-like index not reported" end) as $feels
| "\($conditions|emoji) \($feels); air \($air|f)°F; \($conditions) — NOAA/NWS station \($station), \($p.timestamp)"
