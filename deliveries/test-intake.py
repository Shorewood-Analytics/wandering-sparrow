import json, subprocess, sys
from pathlib import Path
from email.message import EmailMessage
DIR = Path(__file__).resolve().parent
ARGS=[sys.executable,str(DIR/"intake.py"),"--mailbox-id","synthetic","--uidvalidity","5","--uid","10","--received-epoch","1798129800"]
def run(raw,args=ARGS):
    return subprocess.run(args,input=raw,capture_output=True,timeout=5)
m=EmailMessage();m["From"]="Synthetic Clinic <notice@example.invalid>";m["Subject"]="Appointment notice";m["Date"]="Thu, 01 Jan 1970 00:00:00 +0000";m["Message-ID"]="<fake@example.invalid>";m["List-Id"]="list.example.invalid";m.set_content("Please reply");raw=m.as_bytes()
p=run(raw);assert p.returncode==0,p.stderr
j=json.loads(p.stdout);assert j["message"]["epoch"]==1798129800 and j["message"]["bulk"] and j["sender_authentication"]=="not_verified" and j["message"]["subject"].startswith("[Unverified]")
print("PASS intake uses independent receipt time and marks candidate sender")
p=run(raw);assert json.loads(p.stdout)["message"]["id"]==j["message"]["id"]
p=run(raw,[*ARGS[:3],"other",*ARGS[4:]]);assert p.returncode==0 and json.loads(p.stdout)["message"]["id"]!=j["message"]["id"] and json.loads(p.stdout)["message"]["copy_fingerprint"]==j["message"]["copy_fingerprint"]
print("PASS intake stable mailbox-scoped UID identity")
m.add_alternative("<p>Conflicting alternative</p>",subtype="html")
p=run(m.as_bytes());j=json.loads(p.stdout);assert p.returncode==0 and j["body_state"]=="unavailable" and j["delivery_input"] is None and "inspect source" in j["message"]["preview"]
print("PASS intake preserves subject-only candidate if MIME decoder refuses")
p=run(b"From: a@example.invalid\nFrom: b@example.invalid\nSubject: synthetic\n\nbody");assert p.returncode==2 and not p.stdout
print("PASS intake rejects ambiguous sender")
p=run(b"A"* (2*1024*1024+1));assert p.returncode==2 and not p.stdout
print("PASS intake rejects oversized raw input")
m=EmailMessage();m["From"]="Synthetic <a@example.invalid>";m["Subject"]="Bidi \u202e hidden";m.set_content("Body \u009b \u202e marker")
p=run(m.as_bytes());j=json.loads(p.stdout);assert "\u202e" not in j["message"]["subject"] and "\u202e" not in j["message"]["preview"] and "\u009b" not in j["message"]["preview"]
print("PASS intake neutralizes control/format bytes in digest fields")

frame={"uidvalidity":5,"uid":10,"received_epoch":1798129800,"bytes":len(raw)}
args=[sys.executable,str(DIR/"intake.py"),"--mailbox-id","synthetic","--framed"]
encoded=json.dumps(frame).encode()+b"\n"+raw
p=run(encoded,args);assert p.returncode==0 and json.loads(p.stdout)["message"]["epoch"]==1798129800
print("PASS intake reads exact native transport frame")
for bad in (encoded[:-1],encoded+b"x",b'{"uid":1,"uid":2}\n'+raw,b'{}\n'+raw):
    p=run(bad,args);assert p.returncode==2 and not p.stdout,(bad[:96],p.stdout,p.stderr)
print("PASS partial, trailing, duplicate or invalid framing rejected")
