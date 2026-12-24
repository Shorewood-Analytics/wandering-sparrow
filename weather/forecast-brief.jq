# Inputs are two model responses for the same runtime coordinates and IANA zone.
def e:
  if .>=95 then "⛈️" elif (.>=71 and .<=77) or (.>=85 and .<=86) then "❄️"
  elif .>=51 then "🌧️" elif .>=45 then "🌫️" elif .==0 then "☀️"
  elif .==1 or .==2 then "🌤️" else "☁️" end;
def numeric: type=="number";
def times: type=="array" and length>=23 and length<=25 and all(.[];numeric) and ([range(1;length) as $i|.[$i]-.[$i-1]]|all(.[]; .==3600));
$w[0] as $wx | $a[0] as $aq
| select($wx.timezone==$tz and $aq.timezone==$tz)
| select(($wx.hourly.time|times) and ($aq.hourly.time|times) and $wx.hourly.time==$aq.hourly.time)
| $wx.hourly.time as $hours
| select($hours[0]<=$now and $hours[-1]+3600>$now)
| select($wx.current.time<=$now+300 and $wx.current.time>=$now-7200 and $aq.current.time<=$now+300 and $aq.current.time>=$now-7200)
| select($wx.current_units.apparent_temperature=="°F" and $wx.hourly_units.apparent_temperature=="°F" and $aq.current_units.us_aqi=="USAQI" and $aq.hourly_units.us_aqi=="USAQI")
| select(($wx.current.apparent_temperature|numeric) and ($wx.current.weather_code|numeric) and ($aq.current.us_aqi|numeric) and $aq.current.us_aqi>=0)
| select(($wx.hourly.apparent_temperature|length)==($hours|length) and ($wx.hourly.weather_code|length)==($hours|length) and ($aq.hourly.us_aqi|length)==($hours|length))
| select(all($wx.hourly.apparent_temperature[];numeric) and all($wx.hourly.weather_code[];numeric))
| ([range(0;($hours|length)) as $i | {temp:$wx.hourly.apparent_temperature[$i],code:$wx.hourly.weather_code[$i]}]|max_by(.temp)) as $high
| ([range(0;($hours|length)) as $i | select($hours[$i]>=$now) | $aq.hourly.us_aqi[$i]]) as $future
| select(all($future[];numeric and .>=0))
| (if ($future|length)>0 then " → \($future|max|round)" else " (no later forecast hour)" end) as $peak
| "\($wx.current.weather_code|e) \($wx.current.apparent_temperature|round)°F now · \($high.code|e) \($high.temp|round)°F high · AQI \($aq.current.us_aqi|round)\($peak) (model estimates)"
