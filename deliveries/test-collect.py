"""Synthetic native-framed mail only. No accounts/credentials/network."""
import importlib.util
import json
from pathlib import Path
from datetime import datetime, timezone
from email.message import EmailMessage

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("parcel_collect",HERE/"parcel-collect.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
end=int(datetime(2026,12,25,1,tzinfo=timezone.utc).timestamp())
start,*_=m.transport.ruleslib.ledger_window(end)
r={"mailboxes":["a","b"]}
req={"end":end}
def mail(sender,subject,body):
    x=EmailMessage()
    x["From"]=sender;x["Subject"]=subject
    x["Date"]="Mon, 01 Jan 2001 12:00:00 +0000"
    x.set_content(body)
    return x.as_bytes()
T="123456789012";Z="1Z1234567890123456"
relative=mail("TrackingUpdates@fedex.com",f"Your shipment is out for delivery today {T}",f"Tracking ID {T}\nEstimated between 9:00am and 12:30pm")
actual=mail("TrackingUpdates@fedex.com",f"Your shipment was delivered {T}",f"Tracking ID {T}\nDelivered Date Thu, 12/24/2026 2:20pm")
partial=mail("TrackingUpdates@fedex.com",f"Part of your shipment is out for delivery today {T}",f"Tracking ID {T}\nEstimated delivery date Thu, 12/24/2026\nEstimated between 9:00am and 12:30pm")
untracked=mail("mcinfo@ups.com","UPS Update: Package Scheduled for Delivery Tomorrow","Pending tracking number")
ordinary=mail("x@example.invalid","Unrelated","Not a carrier")
bad=mail("TrackingUpdates@fedex.com",f"Your shipment was delivered {T}","Tracking ID 999999999999")
rows={"a":{1:(start,relative),2:(start+60,actual),3:(start+120,partial),4:(start+130,untracked),5:(start-1,ordinary),6:(end,ordinary)},"b":{1:(start+60,relative),2:(start+90,ordinary),3:(start+100,bad)}}
calls=[]
def fetch(alias,op,*args,folder=None):
    calls.append((alias,op,folder))
    if op=="discover-all":return b"[Gmail]/All Mail\n"
    if op=="search":return b"UIDVALIDITY 1\n"+b"".join(f"{i}\n".encode() for i in rows[alias])
    generation,uid=args
    assert generation==1
    epoch,body=rows[alias][uid]
    meta={"uidvalidity":generation,"uid":uid,"received_epoch":epoch}
    if op=="metadata":return json.dumps(meta).encode()
    assert op=="read" and start<=epoch<end
    return json.dumps(dict(meta,bytes=len(body))).encode()+b"\n"+body
def run(f=fetch,all_mail=False,request=req):
    return m.collect(r,request,f,lambda:end+1,all_mail)
z=run();g=z["groups"];c=z["collection"]
assert z["authorization"]=="offline_candidates_only" and c["candidate_uids"]==9 and c["outside_window"]==2 and c["inspected"]==7 and c["matched"]==5 and c["unclassified"]==1 and c["not_matched"]==1 and len(g)==4
assert len(g[0]["sources"])==2 and g[0]["sources"][0]["id"]!=g[0]["sources"][1]["id"]
assert g[0]["candidate"]["date"] is None and g[0]["candidate"]["window"] is None
assert g[1]["candidate"]["delivered_local"]=="2026-12-24T14:20:00"
assert g[2]["candidate"]["partial"] and g[2]["candidate"]["window"]["end"]=="2026-12-24T12:30:00"
assert g[3]["candidate"]["tracking_candidate"] is None and g[3]["candidate"]["date"] is None
assert all(x["candidate"]["verification_required"] for x in g)
print("PASS exact copies grouped, conflicting status and partial/no-ID notices separate, no date inferred from receipt or Date")
assert len(z["unclassified_sources"])==1 and set(z["unclassified_sources"][0])=={"id","received_epoch"}
assert "999999999999" not in json.dumps(z)
print("PASS incomplete classifier reported by opaque source identity, not raw mail")
assert calls[:2]==calls[-2:]==[("a","search",None),("b","search",None)]
print("PASS fixed cutoff and independent final re-enumeration")
calls.clear()
q=run(all_mail=True)
assert q["collection"]["mailbox_scope"]=="gmail_all_special_use_only" and all(x[2]=="[Gmail]/All Mail" for x in calls[2:])
assert q["groups"][0]["sources"][0]["id"]!=g[0]["sources"][0]["id"]
print("PASS All Mail scoped identities and pinned folder")
def reject(f,request=req):
    try:run(f,request=request)
    except ValueError:return
    raise AssertionError("incomplete accepted")
def bad_frame(a,o,*args,folder=None):
    result=fetch(a,o,*args,folder=folder)
    return result+b"x" if o=="read" else result
reject(bad_frame)
print("PASS changed body frame blocks batch")
n=0
def changed(a,o,*args,folder=None):
    global n
    if a=="b" and o=="search":
        n+=1
        if n==2:return b"UIDVALIDITY 1\n"
    return fetch(a,o,*args,folder=folder)
reject(changed)
print("PASS vanished UID rejects whole batch")
def never(*args):raise AssertionError("unexpected fetch")
reject(never,{"end":end+2})
reject(never,{"end":end,"extra":1})
print("PASS future cutoff and invalid request refuse before fetch")
def empty(a,o,*args,folder=None):
    assert o=="search"
    return b"UIDVALIDITY 1\n"
assert run(empty)["collection"]["inspected"]==0
print("PASS independently empty mailbox produces explicit zero inspected")
for sender,subject in (
    ("TrackingUpdates@fedex.com","Delivery exception 123456789012"),
    ("auto-reply@tracking.usps.com","USPS Delivered 1234567890123456789012"),
    ("notice@sub.ups.com","New delivery notice"),
    ("notice@dhl.com","Delivered 1234567890"),
):
    raw=mail(sender,subject,"Unsupported layout")
    try:m.parcel.candidate(raw,None,strict_subject=True)
    except m.parcel.Invalid:pass
    else:raise AssertionError("unsupported carrier ignored")
assert m.parcel.candidate(mail("mcinfo@ups.com.evil.invalid","Unknown","Body"),None,strict_subject=True) is None
print("PASS unsupported known carrier sender or subject explicitly unclassified; spoofed domain suffix not matched")
original=m.transport.enumerate_messages
def skip(aliases,end,fetch,clock,consume,all_mail):
    return original(aliases,end,fetch,clock,lambda b,meta,a:None,all_mail)
m.transport.enumerate_messages=skip
try:reject(fetch)
finally:m.transport.enumerate_messages=original
print("PASS independent manifest comparison rejects skipped callback")
import subprocess
from types import SimpleNamespace
original_run=m.parcel.subprocess.run
def crashed(*args,**kwargs):
    return SimpleNamespace(returncode=-11,stdout=b"")
m.parcel.subprocess.run=crashed
try:
    try:run()
    except OSError:pass
    else:raise AssertionError("native crash misreported as ordinary ambiguity")
finally:m.parcel.subprocess.run=original_run
print("PASS native process crash aborts batch rather than ordinary unclassified")
