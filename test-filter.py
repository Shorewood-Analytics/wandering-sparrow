"""Synthetic only. No real tracking, sender names, or mail bodies."""
import os, subprocess
BIN=os.environ.get("FILTER","./mail-filter")
F="FedEx Delivery Manager <TrackingUpdates@fedex.com>"
U="UPS <mcinfo@ups.com>"
P="USPS Tracking <auto-reply@tracking.usps.com>"
A='"Amazon.com" <order-update@amazon.com>'
T="123456789012"
Z="1Z1234567890123456"
S="1234567890123456789012"
def test(name,frm,sub,body="",expected=0,fields=None):
    content=f"From: {frm}\r\nSubject: {sub}\r\n\r\n{body}".encode()
    p=subprocess.run([BIN],input=content,capture_output=True,timeout=3)
    assert p.returncode==expected, (name,p.returncode,p.stderr)
    if fields is not None:
        assert p.stdout.decode().strip("\n").split("\t")==fields, (name,p.stdout)
    if expected:assert not p.stdout,name
    print("PASS",name)
def raw(name,data,rc):
    p=subprocess.run([BIN],input=data,capture_output=True,timeout=3)
    assert p.returncode==rc,(name,p.returncode,p.stderr)
    if rc: assert not p.stdout
    else: assert p.stdout.rstrip(b"\n").endswith(b"\tverification_required")
    print("PASS",name)
def row(c,s,partial,f,t="",sender=""):
    return [c,s,str(partial),f,t,sender,"verification_required"]
test("FedEx delivered",F,"Your shipment was delivered "+T,"Tracking ID\n"+T+"\nFrom\nSynthetic Shop\n",fields=row("fedex","delivered",0,"TrackingUpdates@fedex.com",T,"Synthetic Shop"))
test("FedEx out for delivery",F,"Your shipment is out for delivery today "+T,fields=row("fedex","out_for_delivery",0,"TrackingUpdates@fedex.com",T))
test("FedEx in transit",F,"Your shipment is on the way "+T,fields=row("fedex","in_transit",0,"TrackingUpdates@fedex.com",T))
test("FedEx partial out",F,"Part of your shipment is out for delivery today "+T,fields=row("fedex","out_for_delivery",1,"TrackingUpdates@fedex.com",T))
test("FedEx partial tomorrow",F,"Part of your shipment is scheduled for delivery tomorrow "+T,fields=row("fedex","scheduled",1,"TrackingUpdates@fedex.com",T))
test("UPS scheduled",U,"UPS Update: Package Scheduled for Delivery Today","From\nSynthetic Shop\n"+Z+"\n",fields=row("ups","scheduled",0,"mcinfo@ups.com",Z,"Synthetic Shop"))
test("UPS delivered without identifiable tracking",U,"Your UPS Package was delivered",fields=row("ups","delivered",0,"mcinfo@ups.com"))
test("UPS same ID twice",U,"UPS: Get Ready for Your Package!","Tracking Number:\n"+Z+"\n"+Z+"\n",fields=row("ups","in_transit",0,"mcinfo@ups.com",Z))
test("UPS conflicting IDs",U,"UPS: Get Ready for Your Package!",Z+"\n1Z9999999999999999\n",expected=2)
test("USPS UTF8",P,"USPS® Expected Delivery by Monday, January 1, 2027 arriving by 1:00pm "+S,"Tracking Number:\n"+S+"\n",fields=row("usps","scheduled",0,"auto-reply@tracking.usps.com",S))
test("Amazon no order ID substitution",A,"Delivered 1 item: Synthetic Widget","Order #\n123-4567890-1234567\n",fields=row("amazon","delivered",0,"order-update@amazon.com"))
test("Amazon out for delivery","shipment-tracking@amazon.com","Out for delivery 1 item: Synthetic Widget",fields=row("amazon","out_for_delivery",0,"shipment-tracking@amazon.com"))
test("Amazon order confirmation excluded",A,"Order confirmation: Synthetic Widget",expected=1)
test("sender suffix attack","FedEx <TrackingUpdates@fedex.com.evil.invalid>","Your shipment was delivered "+T,expected=1)
test("display name spoof","TrackingUpdates@fedex.com <evil@example.invalid>","Your shipment was delivered "+T,expected=1)
test("tracking conflict",F,"Your shipment was delivered "+T,"Tracking ID\n999999999999\n",expected=2)
test("invalid tracking length",F,"Your shipment was delivered 12345678901",expected=2)
test("unknown subject",F,"New service announcement "+T,expected=1)
test("DHL unqualified sender","delivery@dhl.com","Delivered 1234567890",expected=1)
raw("duplicate From",f"From: {F}\nFrom: evil@example.invalid\nSubject: Your shipment was delivered {T}\n\n".encode(),2)
raw("folded Subject",f"From: {F}\nSubject: Your shipment was\n delivered {T}\n\n".encode(),0)
raw("NUL injection",f"From: {F}\nSubject: Your shipment was delivered {T}".encode()+b'\x00evil\n\n',2)
raw("oversized header",b"From: "+b"x"*5000+b"\n\n",2)
raw("missing separator",f"From: {F}\nSubject: Your shipment was delivered {T}\n".encode(),2)
raw("oversized stream",f"From: {F}\nSubject: Your shipment was delivered {T}\n\n".encode()+b"X\n"*270000,2)
raw("spoofed Authentication-Results cannot authorize",f"From: {F}\nSubject: Your shipment was delivered {T}\nAuthentication-Results: mx.google.com; dmarc=pass header.from=fedex.com\n\n".encode(),0)

test("FedEx inline tracking conflict",F,"Your shipment was delivered "+T,"Tracking ID: 999999999999\n",expected=2)
test("UPS inline labels",U,"UPS Update: Package Scheduled for Delivery Today","Tracking Number: "+Z+"\nShipper: Synthetic Shop\n",fields=row("ups","scheduled",0,"mcinfo@ups.com",Z,"Synthetic Shop"))
test("Incomplete label followed by label",U,"UPS Update: Package Scheduled for Delivery Today","Tracking Number:\nShipper: Synthetic Shop\n",expected=2)
if os.path.exists("/dev/full"):
    with open("/dev/full","wb") as sink:
        p=subprocess.run([BIN],input=f"From: {F}\nSubject: Your shipment was delivered {T}\n\n".encode(),stdout=sink,stderr=subprocess.PIPE,timeout=3)
    assert p.returncode==2,p.returncode
    print("PASS mail-filter output failure")
