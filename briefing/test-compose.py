import json,subprocess
x={"date":"Thu, December 24","greeting":"Good morning, Example","signature":["Respectfully,","Example Assistant"],"records":[{"kind":"weather","text":"☀️ 37°F now · 🌤️ 45°F high · AQI 24 → 45","url":None},{"kind":"calendar","text":"9 AM Team call & review","url":"https://example.invalid/join?a=1&b=2"},{"kind":"healthcare","text":"Clinic notice <read>","url":"https://example.invalid/notice"}]}
def run(obj,ok=True):
 p=subprocess.run(["jq","-sce","-f","compose.jq"],input=json.dumps(obj).encode(),capture_output=True,timeout=3)
 assert(p.returncode==0)==ok,(p.returncode,p.stderr,p.stdout)
 return json.loads(p.stdout) if ok else None
j=run(x)
assert j["plain"].index("Team call")<j["plain"].index("Clinic notice")<j["plain"].index("37°F")
assert j["characters"]==len(j["plain"]) and j["words"]==len(j["plain"].split()) and "&amp;" in j["html"] and "&lt;read&gt;" in j["html"] and "https://example.invalid" not in j["plain"]
print("PASS stable briefing order, UTF-8 count, escaped clickable links")
assert run(dict(x,records=[]))=={"action":"noop"};print("PASS empty brief does not send")
run(dict(x,records=[{"kind":"task","text":"Any","url":None}]*5),False);print("PASS task cap enforced")
run(dict(x,records=[{"kind":"news","text":"Any","url":None}]),False);print("PASS unauthorized section rejected")
run(dict(x,records=[{"kind":"calendar","text":"Open","url":"javascript:alert(1)"}]),False);print("PASS untrusted URL scheme rejected")
run(dict(x,records=[{"kind":"healthcare","text":"x "*275+"x","url":None}]),False);print("PASS overlong record refused")
run(dict(x,records=[{"kind":"task","text":"word "*69+"word","url":None}]),False);print("PASS word limit fails without deleting content")
run(dict(x,records=[{"kind":"weather","text":"A","url":None},{"kind":"weather","text":"B","url":None}]),False);print("PASS duplicate weather rejected")

for name,raw in [("duplicate envelope",json.dumps(x)+"\n"+json.dumps(x)),("partial success rejected",json.dumps(x)+"\n{}")]:
 p=subprocess.run(["jq","-sce","-f","compose.jq"],input=raw.encode(),capture_output=True,timeout=3)
 assert p.returncode!=0 and not p.stdout
 print("PASS",name)
