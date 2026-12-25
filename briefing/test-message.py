"""Offline ledger -> RFC MIME, and native SMTPS to an in-memory loopback."""
import hashlib
import importlib.util
import json
import os
import pathlib
import ssl
import subprocess
import sys
import tempfile
import threading
from copy import deepcopy
from datetime import datetime
from email import policy
from email.parser import BytesParser
from zoneinfo import ZoneInfo

here = pathlib.Path(__file__).resolve().parent
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

bm = load("brief_message", here / "brief-message.py")
mock = load("mock", here.parent / "test-mock.py")
cutoff = int(datetime(2026, 12, 24, 18, tzinfo=ZoneInfo("America/Denver")).timestamp())
uid = hashlib.sha256(b"one:77:1").hexdigest()
rules = {"sources":[{"sender":"notice@clinic.example.invalid",
                     "care_subject_prefixes":["Appointment"],
                     "exclude_subject_prefixes":["Sign-in"]}],"mailboxes":["one"]}
x = dict(end=cutoff, enumerations=[dict(mailbox="one",search_since="2026-12-22",
        search_started_epoch=cutoff,search_completed_epoch=cutoff+1,complete=True,
        uidvalidity=77,uids=[1],metadata=[dict(uidvalidity=77,uid=1,received_epoch=cutoff-1)])],
        messages=[dict(id=uid,epoch=cutoff-1,sender="notice@clinic.example.invalid",
        subject="[Unverified] Appointment & follow-up",preview="SENSITIVE_SYNTHETIC_BODY",
        bulk=True,direct=False,important=False,copy_fingerprint=None,sender_authentication="not_verified")],
        date="Thursday",greeting="Good evening",signature=["Respectfully,","Assistant"],
        records=[dict(kind="weather",text="☀️ Feels like 35°F; AQI 24",url=None),
                 dict(kind="task",text="Check <test>",url="https://example.invalid/?a=1&b=2")])
sender, recipient, subject = "mock@example.invalid", "receiver@example.invalid", "Evening briefing"

with tempfile.TemporaryDirectory() as tmp:
    d = pathlib.Path(tmp)
    cfg = d / "ledger.json"
    cfg.write_text(json.dumps(rules)); cfg.chmod(0o600)
    def run(value=x, addresses=(sender,recipient,subject), rc=0):
        p = subprocess.run([sys.executable,str(here/"brief-message.py"),str(cfg),*addresses],
            input=json.dumps(value).encode(),capture_output=True,timeout=15)
        assert p.returncode==rc,(p.returncode,p.stderr)
        if rc:
            assert not p.stdout and b"SENSITIVE" not in p.stderr
        return p.stdout

    output = run()
    assert output==run() and b"SENSITIVE" not in output
    assert b"\r\n" in output and all(len(line)<=998 for line in output.split(b"\r\n"))
    m = BytesParser(policy=policy.default).parsebytes(output)
    assert not m.defects and m["From"]==sender and m["To"]==recipient and m["Subject"]=="[Preview] "+subject
    assert m["X-WSP-Preview"]=="offline-only" and m["Date"].datetime.timestamp()==cutoff
    assert m.get_content_type()=="multipart/alternative" and len(list(m.iter_parts()))==2
    expected=bm.ruleslib.parse(bm.ruleslib.ledger_preview(here,rules,x))
    plain, html = (m.get_body(preferencelist=(t,)).get_content().replace("\r\n","\n").removesuffix("\n") for t in ("plain","html"))
    assert plain==expected["brief"]["plain"] and html==expected["brief"]["html"]
    assert "SENSITIVE" not in plain+html and "&lt;test&gt;" in html and "a=1&amp;b=2" in html
    assert len(plain)<=550 and len(plain.split())<=75 and "☀️" in plain
    print("PASS deterministic private MIME, UTF-8, exact rendered parts, fixed cutoff, safe links")
    assert BytesParser(policy=policy.default).parsebytes(run(addresses=(sender,recipient,"Morning briefing")))["Message-ID"]!=m["Message-ID"]
    y=deepcopy(x); y["greeting"]="Good morning"
    assert BytesParser(policy=policy.default).parsebytes(run(y))["Message-ID"]!=m["Message-ID"]
    print("PASS changed subject or content changes artifact identity")
    for a in ("bad@example.invalid\r\nBcc: victim@example.invalid","a,b@example.invalid","a..b@example.invalid","a@-bad.invalid","a@local","a%route@example.invalid","Name <a@example.invalid>"):
        run(addresses=(sender,a,subject),rc=2)
    run(addresses=(sender,recipient,"bad\nBcc: extra@example.invalid"),rc=2)
    for encoded in ("=?utf-8?Q?=00?=", "=?utf-8?Q?=0D=0ABcc:_evil=40example.invalid?=", "=?utf-8?B?SGVsbG8=?="):
        run(addresses=(sender,recipient,encoded),rc=2)
    print("PASS single explicit address and subject validation blocks literal and encoded header injection")
    def failed_output(fd):
        p=subprocess.run([sys.executable,str(here/"brief-message.py"),str(cfg),sender,recipient,subject],
            input=json.dumps(x).encode(),stdout=fd,stderr=subprocess.PIPE,timeout=15)
        assert p.returncode==2 and p.stderr==b"brief message rejected; no complete artifact\n"
    rd, wr=os.pipe()
    os.close(rd)
    try:failed_output(wr)
    finally:os.close(wr)
    if pathlib.Path("/dev/full").exists():
        with open("/dev/full","wb") as full:failed_output(full)
    print("PASS closed pipe and full output preserve fixed error without traceback")
    for change in ("unknown","incomplete","oversize","body"):
        y=deepcopy(x)
        if change=="unknown":y["messages"][0]["subject"]="[Unverified] Unknown"
        elif change=="incomplete":y["enumerations"][0]["complete"]=False
        elif change=="oversize":y["messages"][0]["subject"]="[Unverified] Appointment "+"word "*100
        else:y["messages"]=[]
        run(y,rc=2)
    y=deepcopy(x); y["messages"]=[]; y["enumerations"][0].update(uids=[],metadata=[]); y["records"]=[]
    run(y,rc=3)
    print("PASS incomplete, unclassified, overflow rejected; empty batch explicit no-op")
    partial=dict(expected,collection={"body_unavailable":1})
    try: bm.render(partial,sender,recipient,subject)
    except ValueError: pass
    else: raise AssertionError("partial body accepted")
    print("PASS collector body-unavailable evidence blocks MIME rendering")
    cert=d/"test-ca.pem"; key=d/"test-key.pem"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1",
        "-keyout",str(key),"-out",str(cert),"-subj","/CN=127.0.0.1",
        "-addext","subjectAltName=IP:127.0.0.1"],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); context.load_cert_chain(cert,key)
    with mock.TLSFixture(mock.SMTP,context) as smtp:
        threading.Thread(target=smtp.serve_forever,daemon=True).start()
        try:
            pfile=d/"preview.txt"; hfile=d/"preview.html"
            pfile.write_text(plain); hfile.write_text(html)
            job=str(m["Message-ID"]).split("@")[0][1:]
            p=subprocess.run([str(here.parent/"mail-send"),"--fixture",str(smtp.server_address[1]),
                str(cert),str(m["Subject"]),job,str(pfile),str(hfile)],input=mock.PASSWORD+b"\n",
                capture_output=True,timeout=25)
            assert p.returncode==0 and len(smtp.messages)==1 and mock.PASSWORD not in p.stdout+p.stderr
            wire=BytesParser(policy=policy.default).parsebytes(smtp.messages[0])
            assert wire["Message-ID"]==m["Message-ID"] and wire["Subject"]==m["Subject"]
            assert wire["From"]==sender and wire["To"]==recipient
            for t, text in (("plain",plain),("html",html)):
                assert wire.get_body(preferencelist=(t,)).get_content().replace("\r\n","\n").removesuffix("\n")==text
            assert b"SENSITIVE" not in smtp.messages[0] and mock.PASSWORD not in smtp.messages[0]
            print("PASS native SMTPS loopback receives exactly preview text, HTML, identity; no live send")
        finally: smtp.shutdown()
