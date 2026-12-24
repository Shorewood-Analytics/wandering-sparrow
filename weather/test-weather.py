"""Deterministic fixtures only. No live endpoint or real user location."""
import json, os, subprocess
BIN=os.environ.get("AQI_BIN","./airnow-select")
NOW="1798129800" # 2026-12-24 16:30 UTC
def call(args,data):
    return subprocess.run(args,input=data.encode(),capture_output=True,timeout=5,text=False)
def aq(q=36,date="12/24/26",clock="9:00",typ="O",area="Example City",state="CO",category="Good",pollutant="OZONE",zone="MST"):
    return f"12/24/26|{date}|{clock}|{zone}|0|{typ}|Y|{area}|{state}|39.0|-105.0|{pollutant}|{q}|{category}|No||Synthetic agency\n"
def check(name,args,data,code=0,contains=""):
    p=call(args,data)
    assert p.returncode==code,(name,p.returncode,p.stderr)
    if contains: assert contains in p.stdout.decode(),(name,p.stdout)
    if code: assert not p.stdout,(name,p.stdout)
    print("PASS",name)
args=[BIN,"aqi","Example City","CO",NOW]
check("ZIP exact",[BIN,"zip","00000"],"City|State|Zipcode|Latitude|Longitude\nExample City|CO|00000|39.0|-105.0\n",contains="Example City\tCO\t39.0\t-105.0")
check("ZIP ambiguity",[BIN,"zip","00000"],"A|CO|00000|39|-105\nB|CO|00000|39|-105\n",2)
check("ZIP no match",[BIN,"zip","00000"],"A|CO|11111|39|-105\n",1)
check("Observed maximum",args,aq()+aq(18,pollutant="PM2.5")+aq(99,typ="F",category="Moderate"),contains="AQI 36 (Good)")
check("Latest only",args,aq(49,clock="8:00")+aq(18,clock="9:00"),contains="AQI 18 (Good)")
check("Forecast rejected",args,aq(200,typ="F",category="Unhealthy"),1)
check("Stale rejected",args,aq(clock="6:00"),1)
check("Future rejected",args,aq(clock="11:00"),2)
check("Conflicting values rejected",args,aq()+aq(35),2)
check("Invalid category rejected",args,aq(100),2)
check("Unknown time zone rejected",args,aq(zone="ABC"),2)
check("Malformed matching observation rejected",args,aq()+aq(200,category="Unhealthy").rstrip()+"|extra|extra\n",2)
check("Malformed matching ZIP rejected",[BIN,"zip","00000"],"A|CO|00000|39|-105\nA|CO|00000|39|-105|extra\n",2)
check("Oversize line rejected",args,"x"*5000+"\n",2)
check("NUL rejected",args,aq()+"\x00\n",2)
wx={"properties":{"station":"https://api.weather.gov/stations/TEST","timestamp":"2026-12-24T16:00:00+00:00","textDescription":"Snow","temperature":{"unitCode":"wmoUnit:degC","qualityControl":"V","value":-8},"windChill":{"unitCode":"wmoUnit:degC","qualityControl":"V","value":-13.75},"heatIndex":{"unitCode":"wmoUnit:degC","qualityControl":"V","value":None}}}
j=["jq","-er","--arg","station","TEST","--argjson","now",NOW,"-f","weather-format.jq"]
check("Weather emoji feels-like",j,json.dumps(wx),contains="❄️ Feels like 7°F")
wx["properties"]["windChill"]["value"]=None
check("Missing index explicit",j,json.dumps(wx),contains="Feels-like index not reported")
wx["properties"]["timestamp"]="2026-12-24T11:00:00+00:00"
check("Weather stale rejected",j,json.dumps(wx),4)
wx["properties"]["timestamp"]="2026-12-24T16:00:00+00:00"
wx["properties"]["station"]="https://api.weather.gov/stations/WRONG"
check("Weather station mismatch rejected",j,json.dumps(wx),4)
wx["properties"]["station"]="https://api.weather.gov/stations/TEST"
wx["properties"]["temperature"]["qualityControl"]="X"
check("Weather QC rejected",j,json.dumps(wx),4)
wx["properties"]["temperature"]["qualityControl"]="V"
model={"current":{"time":1798128000,"apparent_temperature":8.2,"weather_code":73},"current_units":{"apparent_temperature":"°F"}}
check("Weather model explicitly marked",["jq","-er","--arg","kind","weather","--argjson","now",NOW,"-f","model-format.jq"],json.dumps(model),contains="MODEL ESTIMATE, not station observation")
air={"current":{"time":1798128000,"us_aqi":22},"current_units":{"us_aqi":"USAQI"}}
check("AQ model explicitly marked",["jq","-er","--arg","kind","air","--argjson","now",NOW,"-f","model-format.jq"],json.dumps(air),contains="MODEL ESTIMATE, not monitor observation")
air["current_units"]["us_aqi"]="European AQI"
check("AQ model wrong scale rejected",["jq","-er","--arg","kind","air","--argjson","now",NOW,"-f","model-format.jq"],json.dumps(air),4)
import csv, io
SITE=os.environ.get("SITE_BIN","./airnow-site")
header="AQSID,SiteName,Status,EPARegion,Latitude,Longitude,Elevation,GMTOffset,CountryCode,StateName,ValidDate,ValidTime,DataSource,ReportingArea_PipeDelimited,OZONE_AQI,PM10_AQI,PM25_AQI,NO2_AQI,OZONE_Measured,PM10_Measured,PM25_Measured,NO2_Measured,PM25,PM25_Unit,OZONE,OZONE_Unit,NO2,NO2_Unit,CO,CO_Unit,SO2,SO2_Unit,PM10,PM10_Unit".split(",")
def site(site_id,name,latitude,longitude,pm="",ozone="",time="15:00"):
    r=[""]*34
    for index,value in {0:site_id,1:name,2:"Active",4:latitude,5:longitude,8:"US",10:"12/24/2026",11:time,20:"1" if pm else "0",18:"1" if ozone else "0",22:pm,23:"UG/M3" if pm else "",24:ozone,25:"PPB" if ozone else "",16:"17" if pm else "",14:"24" if ozone else ""}.items():r[index]=value
    return r
def table(*rows):
    o=io.StringIO();w=csv.writer(o,quoting=csv.QUOTE_ALL);w.writerows([header,*rows]);return o.getvalue()
sargs=[SITE,"39","-105","25",NOW]
check("Separate nearest pollutant sites",sargs,table(site("00001","Near, \"quoted\" PM","39.01","-105","3.2"),site("00002","Ozone site","39.02","-105",ozone="26")),contains='PM2.5 3.2 UG/M3 (site AQI 17) — Near, "quoted" PM')
check("Separate ozone site",sargs,table(site("00001","Near PM","39.01","-105","3.2"),site("00002","Ozone site","39.02","-105",ozone="26")),contains="OZONE 26 PPB (site AQI 24) — Ozone site")
check("No out-of-radius site",sargs,table(site("00001","Far","42","-105","3.2")),1)
check("Reject stale site reading",sargs,table(site("00001","Stale","39","-105","3.2",time="10:00")),1)
check("Reject unfinished measurement",sargs,table(site("00001","Incomplete","39","-105","3.2",time="16:00")),1)
check("Reject malformed CSV",sargs,",".join(header)+"\n\"broken\n",2)
check("UTC file path without hardcoded location",[SITE,"path",NOW,"1"],"",contains="/airnow/2026/20261224/HourlyAQObs_2026122415.dat")
import tempfile
with tempfile.TemporaryDirectory() as tmp:
    base=int(NOW)-16*3600-1800; hours=[base+i*3600 for i in range(24)]
    w={"timezone":"Etc/UTC","current":{"time":int(NOW)-1800,"apparent_temperature":37,"weather_code":0},"current_units":{"apparent_temperature":"°F"},"hourly":{"time":hours,"apparent_temperature":[30]*23+[45],"weather_code":[0]*23+[2]},"hourly_units":{"apparent_temperature":"°F"}}
    a={"timezone":"Etc/UTC","current":{"time":int(NOW)-1800,"us_aqi":24},"current_units":{"us_aqi":"USAQI"},"hourly":{"time":hours,"us_aqi":[200]*17+[45]*7},"hourly_units":{"us_aqi":"USAQI"}}
    from pathlib import Path
    x=Path(tmp)/"wx";y=Path(tmp)/"aq"
    def forecast(label,code=0,contains=""):
        x.write_text(json.dumps(w));y.write_text(json.dumps(a))
        check(label,["jq","-ner","--argjson","now",NOW,"--arg","tz","Etc/UTC","--slurpfile","w",str(x),"--slurpfile","a",str(y),"-f","forecast-brief.jq"],"",code,contains)
    forecast("Brief forecast excludes past high AQI",contains="☀️ 37°F now · 🌤️ 45°F high · AQI 24 → 45 (model estimates)")
    a["hourly"]["us_aqi"][-1]=None
    forecast("Missing future AQI rejects incomplete peak",4)
    a["hourly"]["us_aqi"][-1]=45
    a["timezone"]="Different/Zone"
    forecast("Mismatched forecast zone rejected",4)

if os.path.exists("/dev/full"):
    for label, cmd, data in [("AQI output failure",args,aq()),("ZIP output failure",[BIN,"zip","00000"],"A|CO|00000|39|-105\n"),("Site output failure",sargs,table(site("00001","Near","39","-105","3.2")))]:
        with open("/dev/full","wb") as sink:
            proc=subprocess.run(cmd,input=data.encode(),stdout=sink,stderr=subprocess.PIPE,timeout=5)
        assert proc.returncode==2,(label,proc.returncode,proc.stderr)
        print("PASS",label)

with tempfile.TemporaryDirectory() as tmp:
    w["current"]["time"]=hours[-1];a["current"]["time"]=hours[-1];a["timezone"]="Etc/UTC"
    x=Path(tmp)/"wx";y=Path(tmp)/"aq"
    x.write_text(json.dumps(w));y.write_text(json.dumps(a))
    check("Final hour still reports current AQI",["jq","-ner","--argjson","now",str(hours[-1]+60),"--arg","tz","Etc/UTC","--slurpfile","w",str(x),"--slurpfile","a",str(y),"-f","forecast-brief.jq"],"",contains="no later forecast hour")
# Whole wrapper: stub all external calls, including the clock; stdin is deliberately empty.
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    fixtures={
      "point":{"properties":{"observationStations":"https://api.weather.gov/gridpoints/ABC/1,2/stations"}},
      "stations":{"features":[{"properties":{"stationIdentifier":"TEST"}}]},
      "obs":wx,
      "aqi":aq(),
      "site":table(site("00001","Synthetic PM","39","-105","3.2"))
    }
    for key,value in fixtures.items():
        (d/key).write_text(json.dumps(value) if isinstance(value,dict) else value)
    (d/"date").write_text("#!/bin/sh\nprintf '%s\\n' "+NOW+"\n")
    (d/"curl").write_text("""#!/bin/sh
set -eu
while [ "$#" -gt 0 ]; do
  case "$1" in
    -o) out=$2; shift 2;;
    https://*) url=$1; shift;;
    *) shift;;
  esac
done
case "$url" in
  */points/*) key=point;;
  */gridpoints/*) key=stations;;
  */observations/latest) key=obs;;
  */reportingarea.dat) key=aqi;;
  */HourlyAQObs_*.dat) key=site;;
  *) exit 1;;
esac
cp "$FIXTURE_DIR/$key" "$out"
""")
    for f in ("date","curl"): (d/f).chmod(0o700)
    env=dict(os.environ,PATH=tmp+":"+os.environ["PATH"],FIXTURE_DIR=tmp,WEATHER_TMPDIR=tmp)
    proc=subprocess.run(["sh","weather.sh","39","-105","Example City","CO"],stdin=subprocess.DEVNULL,capture_output=True,timeout=10,env=env)
    assert proc.returncode==0,(proc.stdout,proc.stderr)
    assert b"PM2.5 3.2 UG/M3" in proc.stdout,(proc.stdout,proc.stderr)
    assert b"AQI 36 (Good)" in proc.stdout
    print("PASS full wrapper supplies site file without stdin")
