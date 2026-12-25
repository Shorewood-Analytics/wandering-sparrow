"""Invented fixtures only; no carrier lookups or real mail."""
import json
import pathlib
import subprocess
import sys
from email.message import EmailMessage

HERE=pathlib.Path(__file__).resolve().parent
P=HERE/"parcel-candidate.py"
F="TrackingUpdates@fedex.com";U="mcinfo@ups.com";S="auto-reply@tracking.usps.com";A="order-update@amazon.com"
T="123456789012";Z="1Z1234567890123456";N="1234567890123456789012"
def raw(name,message,rc=0,date="2026-12-24"):
    p=subprocess.run([sys.executable,str(P),date],input=message,capture_output=True,timeout=10)
    assert p.returncode==rc,(name,p.returncode,p.stderr)
    if rc:
        assert not p.stdout and (p.stderr==b"" if rc==1 else p.stderr==b"parcel candidate incomplete; no result emitted\n"),(name,p.stdout,p.stderr)
        print("PASS",name);return None
    x=json.loads(p.stdout)
    assert x["verification_required"] and x["sender_authentication"]=="not_verified" and x["carrier_status"]=="not_checked"
    assert "https:" not in p.stdout.decode() and "secret fixture" not in p.stdout.decode()
    print("PASS",name);return x
def msg(name,sender,subject,body,rc=0,date="2026-12-24",html=False,photo=False):
    m=EmailMessage()
    m["From"]=sender;m["Subject"]=subject
    m["Authentication-Results"]="fake.example.invalid; dkim=pass"
    m.set_content(body,subtype="html" if html else "plain")
    if photo:m.add_attachment(b"secret fixture",maintype="image",subtype="jpeg",filename="secret fixture.jpg")
    return raw(name,m.as_bytes(),rc,date)

x=msg("UPS explicit labeled window and sender",U,"UPS Update: Package Scheduled for Delivery Today",
      f"Tracking Number: {Z}\nShipper: Synthetic Shop\nScheduled Delivery: Thursday, December 24, 2026\nEstimated Delivery Window: 9:00 AM to 12:30 PM\nhttps://evil.invalid/secret fixture")
assert x["tracking_candidate"]==Z and x["shipment_sender_hint"]=="Synthetic Shop" and x["window"]=={"start":"2026-12-24T09:00:00","end":"2026-12-24T12:30:00"} and x["eta_state"]=="email_candidate_not_carrier_verified"
x=msg("UPS today date-only without fabricated window",U,"UPS Update: Package Scheduled for Delivery Today",Z)
assert x["date"]=="2026-12-24" and x["window"] is None
x=msg("UPS actual timestamp candidate",U,"Your UPS Package was delivered",f"Tracking Number {Z}\nDelivered Date: Thu, 12/24/2026 2:20pm",photo=True)
assert x["delivered_local"]=="2026-12-24T14:20:00" and x["photo_candidates"]==[]
x=msg("UPS tomorrow with untracked candidate",U,"UPS Update: Package Scheduled for Delivery Tomorrow","Pending tracking number from seller")
assert x["tracking_candidate"] is None and x["date"]=="2026-12-25" and x["window"] is None
x=msg("USPS by time is not a delivery window",S,f"USPS® Expected Delivery by Thursday, December 24, 2026 arriving by 1:00pm {N}",f"Tracking Number {N}")
assert x["tracking_candidate"]==N and x["by_local"]=="2026-12-24T13:00:00" and x["window"] is None
x=msg("USPS date-only candidate",S,f"USPS Expected Delivery by Thursday, December 24, 2026 {N}","")
assert x["date"]=="2026-12-24" and x["by_local"] is None
x=msg("USPS wrong weekday suppresses estimate",S,f"USPS Expected Delivery by Monday, December 24, 2026 {N}","")
assert x["date"] is None and x["eta_state"]=="unresolved"
x=msg("USPS conflicting subject and body suppress estimate",S,f"USPS Expected Delivery by Thursday, December 24, 2026 {N}","Estimated Delivery Date: Friday, December 25, 2026")
assert x["date"] is None and x["eta_state"]=="unresolved"
x=msg("FedEx HTML only actual alternate attachment",F,f"Your shipment was delivered {T}",
      f"<html><div>Delivered Date Thu, 12/24/2026 2:20pm</div><div>Tracking ID</div><div>{T}</div><img src='https://evil.invalid/secret fixture'></html>",html=True,photo=True)
assert x["delivered_local"]=="2026-12-24T14:20:00" and x["photo_candidates"]==[{"type":"image/jpeg","size":14,"proof_verified":False}]
x=msg("FedEx partial window scoped to partial shipment",F,f"Part of your shipment is out for delivery today {T}",f"Tracking ID {T}\nEstimated between 9:00am and 12:30pm")
assert x["partial"] and x["window"]["start"]=="2026-12-24T09:00:00"
msg("FedEx contradictory body tracking rejected",F,f"Your shipment was delivered {T}","Tracking ID 999999999999",rc=2)
msg("FedEx malformed strict body rejected",F,f"Your shipment was delivered {T}",f"Tracking ID {T}",rc=2)
msg("FedEx contradictory weekday rejected",F,f"Your shipment was delivered {T}",f"Tracking ID {T}\nDelivered Date Mon, 12/24/2026 2:20pm",rc=2)
msg("FedEx unsupported explicit date label rejected",F,f"Your shipment is out for delivery today {T}",f"Tracking ID {T}\nEstimated delivery date TBD\nEstimated between 9:00am and 12:30pm",rc=2)
msg("FedEx transit with contradictory delivered field rejected",F,f"Your shipment is on the way {T}",f"Tracking ID {T}\nDelivered Date Thu, 12/24/2026 2:20pm",rc=2)
msg("FedEx unsupported alternate actual rejected",F,f"Your shipment was delivered {T}",f"Tracking ID {T}\nDelivered Date Thu, 12/24/2026 2:20pm\nDelivered at 5pm",rc=2)
msg("FedEx valid and malformed repeated actual rejected",F,f"Your shipment was delivered {T}",f"Tracking ID {T}\nDelivered Date Thu, 12/24/2026 2:20pm\nDelivered Date Thu, 12/24/2026 5 pm",rc=2)
msg("FedEx valid and malformed repeated window rejected",F,f"Your shipment is out for delivery today {T}",f"Tracking ID {T}\nEstimated between 9:00am and 12:30pm\nEstimated between 10am and 2pm",rc=2)
x=msg("FedEx explicit relative tomorrow window",F,f"Your shipment is scheduled for delivery tomorrow {T}",f"Tracking ID {T}\nEstimated between 9:00am and 12:30pm")
assert x["date"]=="2026-12-25" and x["window"]["end"]=="2026-12-25T12:30:00"
for zone in ("+02:00"," -0700"," UTC"," MDT"," America/Denver"," cet"):
    msg("FedEx actual explicit zone not silently discarded "+zone,F,f"Your shipment was delivered {T}",f"Tracking ID {T}\nDelivered Date Thu, 12/24/2026 2:20pm{zone}",rc=2)
    msg("FedEx window explicit zone not silently discarded "+zone,F,f"Your shipment is out for delivery today {T}",f"Tracking ID {T}\nEstimated between 9:00am and 12:30pm{zone}",rc=2)
msg("UPS tracking-shaped shipper cannot be tracking",U,"UPS: Get Ready for Your Package!",f"Shipper: {Z}",rc=2)
msg("UPS untrusted shipper URL cannot leak",U,"UPS: Get Ready for Your Package!",f"Shipper: Synthetic https://evil.invalid/secret\n{Z}",rc=2)
msg("UPS contradictory delivered prefix not recognized",U,"Your UPS Package was delivered? Not yet",Z,rc=1)
msg("UPS malformed inline second tracking rejected",U,"UPS: Get Ready for Your Package!",f"Tracking Number: {Z}\nTracking Number 1Z9999999999999999",rc=2)
msg("UPS malformed tracking colons rejected",U,"UPS: Get Ready for Your Package!",f"Tracking Number::{Z}",rc=2)
x=msg("UPS conflicting dates retain ID but no estimate",U,"UPS Update: Package Scheduled for Delivery Today",f"Tracking ID: {Z}\nScheduled Delivery: Friday, December 25, 2026")
assert x["date"] is None and x["tracking_candidate"]==Z and x["eta_state"]=="unresolved"
x=msg("UPS conflicting or overnight windows unresolved",U,"UPS Update: Package Scheduled for Delivery Today",f"{Z}\nDelivery Window: 11:00pm - 1:00am")
assert x["date"] is None and x["window"] is None
x=msg("UPS no delivery from pickup status",U,"UPS: Get Ready for Your Package!",f"{Z}\nDelivered Date: 2026-12-24 1:00pm")
assert x["delivered_local"] is None
x=msg("Amazon order number never becomes tracking or ETA",A,"Delivered 1 item: Synthetic Widget","Order #123-4567890-1234567\nDelivered Date: 2026-12-24 1:00pm")
assert x["tracking_candidate"] is None and x["date"] is None and x["status_hint"]=="delivered"
msg("Unknown DHL sender not guessed","delivery@dhl.com","Delivered 1234567890","Tracking Number: 1234567890",rc=1)
msg("Spoofed suffix domain not a carrier","mcinfo@ups.com.evil.invalid","UPS Update: Package Scheduled for Delivery Today",Z,rc=1)
msg("Display name spoof not a carrier","\"mcinfo@ups.com\" <attacker@example.invalid>","UPS Update: Package Scheduled for Delivery Today",Z,rc=1)
msg("Invalid caller calendar date blocks parser",U,"UPS Update: Package Scheduled for Delivery Today",Z,rc=2,date="2026-02-30")
raw("Repeated sender rejected",b"From: mcinfo@ups.com\r\nFrom: evil@example.invalid\r\nSubject: UPS: Get Ready for Your Package!\r\n\r\n"+Z.encode(),2)
raw("Oversized raw message fails without result",b"x"*(2*1024*1024+1),2)
raw("Encoded header newline injection blocked",b"From: mcinfo@ups.com\r\nSubject: =?utf-8?b?VVBTClRyYWNraW5nIE5hbWU=?=\r\n\r\n"+Z.encode(),2)
