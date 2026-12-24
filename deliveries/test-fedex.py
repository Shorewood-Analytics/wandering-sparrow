import json,subprocess
def run(subject,text,ok=True):
 j={"from":"FedEx Delivery Manager <TrackingUpdates@fedex.com>","subject":subject+" 123456789012","text":text+" Tracking ID 123456789012","attachments":[]}
 p=subprocess.run(["jq","-ce","--arg","message_local_date","2026-12-24","-f","fedex-candidate.jq"],input=json.dumps(j).encode(),capture_output=True,timeout=3)
 assert (p.returncode==0)==ok,(p.returncode,p.stderr,p.stdout)
 return json.loads(p.stdout) if ok else None
r=run("Your shipment is on the way","Estimated delivery date Thu 12/24/2026 Estimated between 9:30am and 1:30pm")
assert r["window"]=={"start":"2026-12-24T09:30:00","end":"2026-12-24T13:30:00"} and r["verification_required"];print("PASS FedEx original estimated window")
r=run("Your shipment is out for delivery today","Scheduled delivery Estimated between 10:13am and 2:13pm")
assert r["window"]["start"]=="2026-12-24T10:13:00";print("PASS FedEx revised today window")
r=run("Your shipment was delivered","Delivered Date Thu, 12/24/2026 2:20pm")
assert r["delivered_local"]=="2026-12-24T14:20:00" and r["window"] is None;print("PASS exact delivery timestamp")
r=run("Part of Your shipment is on the way","Estimated delivery date Thu 12/24/2026")
assert r["partial"] and r["window"] is None;print("PASS partial date-only estimate")
run("Your shipment is out for delivery today","Estimated between 10:13am and 2:13pm Tracking ID 999999999999",False);print("PASS conflicting ID rejected")
run("Your shipment is on the way","Estimated delivery date Tue 02/30/2026",False);print("PASS invalid date rejected")
run("Your shipment is out for delivery today","Estimated between 9:30pm and 1:30am",False);print("PASS cross-midnight ambiguous rejected")
from email.message import EmailMessage
m=EmailMessage()
m["From"]="FedEx Delivery Manager <TrackingUpdates@fedex.com>"
m["Subject"]="Your shipment was delivered 123456789012"
m.set_content("<html><body><div>Delivered Date Thu, 12/24/2026 2:20pm</div><div>Tracking ID</div><div>123456789012</div></body></html>"+" "*215000,subtype="html")
m.add_attachment(b"fakejpeg",maintype="image",subtype="jpeg",filename="fixture.jpg")
p=subprocess.run(["python3","normalize-mail.py"],input=m.as_bytes(),capture_output=True,timeout=3)
assert p.returncode==0,p.stderr
q=subprocess.run(["jq","-ce","--arg","message_local_date","2026-12-24","-f","fedex-candidate.jq"],input=p.stdout,capture_output=True,timeout=3)
assert q.returncode==0,q.stderr
j=json.loads(q.stdout);assert j["delivered_local"]=="2026-12-24T14:20:00" and j["photo_candidates"]==[{"type":"image/jpeg","size":8,"proof_verified":False}]
print("PASS large MIME delivery timestamp and separate photo candidate")

run("Your shipment is out for delivery today","Estimated between 10:13am and 2:13pm Tracking ID: 999999999999",False);print("PASS colon tracking conflict rejected")
run("Your shipment is out for delivery today","Estimated delivery date Tue 12/29/2026 Estimated between 10:13am and 2:13pm",False);print("PASS contradictory today date rejected")
run("Your shipment is scheduled for delivery tomorrow","Estimated delivery date Tue 12/29/2026 Estimated between 10:13am and 2:13pm",False);print("PASS contradictory tomorrow rejected")
run("Your shipment is out for delivery today","Estimated between 10:13am and 2:13pm Tracking ID: bad",False);print("PASS malformed labeled tracking rejected")
